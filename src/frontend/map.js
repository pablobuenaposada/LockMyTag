import { maplibreGL } from '@maplibre/maplibre-gl-leaflet'
import * as L from 'leaflet'
import {
  fetchRoute,
  fetchTagsForMap,
  logout,
  setCredentials,
  setSafePlaceActive,
  UnauthorizedError,
} from './api.js'
import { batteryIconSvg } from './battery.js'
import { tagColor, tagHue } from './colors.js'
import { daysOfWeek } from './constants.js'
import { logoIconSvg } from './logo.js'

// Rows and popups are built as HTML strings, and a tag's name and emoji come
// from the database, so anything going into one has to be escaped first
const ESCAPES = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  '\'': '&#39;',
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, character => ESCAPES[character])
}

// 21:00:00 -> 21:00
function withoutSeconds(time) {
  return time.slice(0, 5)
}

// The API sends ISO timestamps with an offset; show them in the browser's own
// time zone and locale, e.g. 29 Oct 2026, 14:05:09
const localTimeFormat = new Intl.DateTimeFormat(undefined, {
  dateStyle: 'medium',
  timeStyle: 'medium',
})

function localTime(dateString) {
  return localTimeFormat.format(new Date(dateString))
}

function timeSince(dateString) {
  const now = new Date()
  const date = new Date(dateString)
  const seconds = Math.floor((now - date) / 1000)

  if (seconds < 60)
    return `${seconds} sec. ago`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60)
    return `${minutes} min. ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24)
    return `${hours} hours ago`
  const days = Math.floor(hours / 24)
  return `${days} days ago`
}

// A tag shows its own emoji if it has one, otherwise the padlock in its colour
function createTagIcon(color, hue, emoji) {
  const html = emoji
    ? `<span class="tag-emoji" style="--hue:${hue}">${escapeHtml(emoji)}</span>`
    : logoIconSvg.replace(/<svg([^>]*)>/, `<svg$1 fill="${color}">`)
  return L.divIcon({
    className: '',
    html,
    // Each gets a box its own shape — the logo is portrait, the emoji square —
    // and both are anchored at the foot so the marker points at the same spot
    iconSize: emoji ? [38, 38] : [24, 38],
    iconAnchor: emoji ? [19, 38] : [12, 38],
    popupAnchor: [0, -32],
  })
}

function isoDate(date) {
  // Local calendar date, not UTC — the picker and the backend both mean local days
  const offsetMs = date.getTimezoneOffset() * 60000
  return new Date(date.getTime() - offsetMs).toISOString().slice(0, 10)
}

const map = L.map('map', { maxZoom: 19, attributionControl: false })

maplibreGL({
  style: 'https://tiles.openfreemap.org/styles/positron',
  attribution:
    '<a href="https://openfreemap.org">OpenFreeMap</a> '
    + '<a href="https://www.openstreetmap.org/copyright">&copy; OpenStreetMap contributors</a>',
}).addTo(map)

// Show entire world map
map.fitBounds([
  [-85, -180],
  [85, 180],
])

map.createPane('lockArea')
map.getPane('lockArea').style.zIndex = 380

map.createPane('routeBase')
map.getPane('routeBase').style.zIndex = 390
const routeBaseRenderer = L.canvas({ pane: 'routeBase', padding: 0.5 })

// A line that will not fit shrinks its text rather than being cut short. CSS
// cannot size text to its container, so it has to be measured.
const ROW_MIN_FONT = 9

function shrinkToFit(line) {
  line.style.fontSize = ''
  let size = Number.parseFloat(getComputedStyle(line).fontSize)
  while (line.scrollWidth > line.clientWidth && size > ROW_MIN_FONT) {
    size -= 0.5
    line.style.fontSize = `${size}px`
  }
}

function fitTagRows() {
  document.querySelectorAll('.tag-head, .tag-schedule').forEach(shrinkToFit)
}

const sidebar = document.getElementById('tags-list')
sidebar.parentElement.classList.add('hidden')
let loginTemplatePromise

function loadLoginTemplate() {
  if (!loginTemplatePromise) {
    loginTemplatePromise = fetch(`${window.location.origin}/login.html`).then(
      (response) => {
        if (!response.ok)
          throw new Error('Could not load login template')
        return response.text()
      },
    )
  }
  return loginTemplatePromise
}

async function showLoginPage() {
  let loginPage = document.getElementById('login-page')
  if (!loginPage) {
    loginPage = document.createElement('div')
    loginPage.id = 'login-page'
    loginPage.innerHTML = await loadLoginTemplate()
    document.body.appendChild(loginPage)
  }

  const loginError = document.getElementById('login-error')
  if (!loginError)
    return

  loginError.textContent = ''

  const form = document.getElementById('login-form')
  form.onsubmit = async (event) => {
    event.preventDefault()
    const username = document.getElementById('username').value
    const password = document.getElementById('password').value

    try {
      await setCredentials(username, password)
      await loadMap()
      loginPage.remove()
    }
    catch (error) {
      // Logged in but the map would not load: do not leave a session behind
      logout().catch(() => {})
      loginError.textContent
        = error instanceof UnauthorizedError
          ? 'Invalid username or password. Please try again.'
          : 'Could not login right now. Please try again.'
    }
  }
}

let routeLayer = null
let routeFrame = null
let lockAreaCircle = null
// Which pin opened the area. Every pin for that lock lights up, but only the
// one actually clicked puts it away again — otherwise clicking a sibling pin
// reads as "already shown" and hides the circle you were trying to keep.
let lockAreaPin = null

function clearLockArea() {
  if (lockAreaCircle) {
    map.removeLayer(lockAreaCircle)
    lockAreaCircle = null
  }
  lockAreaPin = null
}

// The circle a scheduled lock watches: centre plus its radius in metres, drawn
// so you can see whether the tag is meant to be inside it right now
function showLockArea(lock, name, color, hasActivePlaces) {
  clearLockArea()

  const when = lock.schedules
    .slice()
    .sort((a, b) => a.day - b.day || a.start_time.localeCompare(b.start_time))
    .map(s =>
      escapeHtml(
        `${daysOfWeek[s.day]} ${withoutSeconds(s.start_time)} - ${withoutSeconds(s.end_time)}`,
      ),
    )
    .join('<br>')

  lockAreaCircle = L.circle([lock.latitude, lock.longitude], {
    pane: 'lockArea',
    radius: lock.radius,
    color,
    weight: 2,
    opacity: 0.85,
    dashArray: '6 4',
    className: 'lock-area-circle', // its dashes march round, see styles.css
    fillColor: color,
    fillOpacity: 0.1,
  })
    .bindPopup(
      `<b>${escapeHtml(name)}</b><br>Lock area · ${escapeHtml(lock.radius)} m<br>${when}<br>${
        hasActivePlaces ? 'Its active safe places count too<br>' : ''
      }<a href="https://www.google.com/maps?q=${lock.latitude},${lock.longitude}" target="_blank">View on Google Maps</a>`,
    )
    .addTo(map)

  // A 1 km radius overflows the view at the zoom a tag click leaves you at,
  // so frame the circle rather than drawing it off screen
  map.fitBounds(lockAreaCircle.getBounds(), {
    paddingBottomRight: [250, 0],
    maxZoom: 17,
    animate: true,
  })
}

let placesLayer = null
let placesTag = null
const placeCircles = {}

function clearPlaces() {
  if (placesLayer) {
    map.removeLayer(placesLayer)
    placesLayer = null
  }
  placesTag = null
  for (const id in placeCircles) delete placeCircles[id]
  sidebar.querySelectorAll('.places-toggle').forEach((button) => {
    button.textContent = 'Show'
  })
}

// The sidebar sits over the right of the map and is a share of the window, so
// measure it rather than guess, or what is meant to be centred ends up behind it
const SIDEBAR_MIN_WIDTH = 260 // as in styles.css

function sidebarWidth() {
  // Still hidden while the map first loads, when it measures nothing
  return Math.max(
    document.getElementById('sidebar').offsetWidth,
    SIDEBAR_MIN_WIDTH,
  )
}

function sidebarPadding() {
  return [sidebarWidth(), 0]
}

// Flying rather than panning: places are often kilometres apart, and a pan at
// street level streams every tile in between, which flickers like scrolling
// too fast. Flying zooms out first, so there is far less to draw on the way.
function fitPlace(bounds) {
  map.flyToBounds(bounds, {
    paddingBottomRight: sidebarPadding(),
    maxZoom: 17,
    duration: 1,
  })
}

function placeName(place, index) {
  return place.label || `Place ${index + 1}`
}

function placeSummary(place) {
  return place.source === 'manual'
    ? 'added by hand'
    : `${Math.round(place.hours_spent)} h over ${place.days_seen} days`
}

// Every place of a tag at once, so you can see how its usual whereabouts are
// covered. Drawn in the tag's colour like a lock area; the short marching
// dots, against a lock area's long dashes, tell the two apart.
function showPlaces(tagId, places, name, color, { fit = true } = {}) {
  clearPlaces()
  const circles = places.map((place, index) => {
    const circle = L.circle([place.latitude, place.longitude], {
      pane: 'lockArea',
      radius: place.radius,
      color,
      weight: 2,
      opacity: 0.85,
      dashArray: '2 4',
      className: 'safe-place-circle', // its dashes march round, see styles.css
      fillColor: color,
      fillOpacity: 0.12,
    }).bindPopup(
      `<b>${escapeHtml(name)}</b><br>Safe place · ${escapeHtml(placeName(place, index))}<br>`
      + `${escapeHtml(placeSummary(place))} · ${escapeHtml(place.radius)} m<br>`
      + `<a href="https://www.google.com/maps?q=${place.latitude},${place.longitude}" target="_blank">View on Google Maps</a>`,
    )
    placeCircles[place.id] = circle
    return circle
  })
  if (!circles.length)
    return
  placesLayer = L.featureGroup(circles).addTo(map)
  placesTag = tagId
  if (fit)
    fitPlace(placesLayer.getBounds())
}

function placesHtml(loc, places, color) {
  const adminLink = `${window.location.origin}/admin/safe_places/safeplace/?tag__name=${encodeURIComponent(loc.name)}`
  const rows = places.length
    ? places
        .map(
          // Ticked when the place is active, that is counted as safe; anyone
          // who can see the tag may change it. It sits beside the row, as a
          // button cannot hold another control.
          (place, index) => `<div class="place-item">
            <span class="place-active" title="Active">
              <input type="checkbox" aria-label="Active" data-place="${escapeHtml(place.id)}"
                ${place.active ? 'checked' : ''}>
            </span>
            <button type="button" class="place-row" data-place="${escapeHtml(place.id)}">
              <span class="place-name">${escapeHtml(placeName(place, index))}</span>
              <span class="place-summary">${escapeHtml(placeSummary(place))}</span>
            </button>
          </div>`,
        )
        .join('')
    : '<div class="places-note">None yet — they appear once the tag has a few days of history.</div>'
  // The rows take the tag's own colour, so they read as part of its panel
  return `<div class="tag-places" style="--tag-color:${color}">
    <div class="tag-section-title">Safe places
      ${places.length ? '<button type="button" class="places-toggle">Show</button>' : ''}
    </div>
    ${rows}
    <div class="places-edit"><a href="${adminLink}">edit safe places</a></div>
  </div>`
}

function clearRoute() {
  if (routeFrame) {
    cancelAnimationFrame(routeFrame)
    routeFrame = null
  }
  if (routeLayer) {
    map.removeLayer(routeLayer)
    routeLayer = null
  }
}

const ROUTE_FADE_SEGMENTS = 30
// One dot runs the whole route on a loop, so direction is read from the motion
// rather than from clutter laid over the route
const ROUTE_LOOP_MS = 8000
const ROUTE_TAIL_FRACTION = 0.07
const ROUTE_POINT_RADIUS = 3
const stillPlease = window.matchMedia('(prefers-reduced-motion: reduce)')

// Flies for the same reason as fitPlace: tags are often far apart. The popup
// waits for the landing, as an open popup pans the map to fit itself and that
// would fight the flight.
function zoomToTag(marker) {
  marker.closePopup()
  map.once('moveend', () => marker.openPopup())
  map.flyTo(marker.getLatLng(), map.getMaxZoom(), { duration: 1 })
}

function endpointMarker(latLng, fillColor, name, label, timestamp) {
  return L.circleMarker(latLng, {
    radius: 7,
    color: '#fff',
    weight: 2,
    fillColor,
    fillOpacity: 1,
  }).bindPopup(
    `<b>${escapeHtml(name)}</b><br>${escapeHtml(label)}<br>${escapeHtml(localTime(timestamp))}`,
  )
}

function distancesAlong(points) {
  const travelled = [0]
  for (let i = 1; i < points.length; i++) {
    travelled.push(
      travelled[i - 1] + L.latLng(points[i - 1]).distanceTo(points[i]),
    )
  }
  return travelled
}

// Where along the route a given distance falls. Binary search rather than a
// walking cursor, so the dot can wrap back to the start without bookkeeping.
function positionAt(points, travelled, distance) {
  let low = 1
  let high = points.length - 1
  while (low < high) {
    const mid = (low + high) >> 1
    if (travelled[mid] < distance)
      low = mid + 1
    else high = mid
  }
  const length = travelled[low] - travelled[low - 1]
  const ratio = length ? (distance - travelled[low - 1]) / length : 0
  const from = points[low - 1]
  const to = points[low]
  return {
    index: low,
    latLng: [
      from[0] + (to[0] - from[0]) * ratio,
      from[1] + (to[1] - from[1]) * ratio,
    ],
  }
}

// The stretch of route just behind the dot, so it reads as a comet rather than
// a bead sliding along a wire
function tailPoints(points, travelled, head, length) {
  const from = positionAt(points, travelled, Math.max(0, head - length))
  const to = positionAt(points, travelled, head)
  return [from.latLng, ...points.slice(from.index, to.index), to.latLng]
}

function runningDot(points, color) {
  const travelled = distancesAlong(points)
  const total = travelled[points.length - 1]
  if (!total)
    return [] // Tag never moved, so there is no direction to show

  const tailLength = total * ROUTE_TAIL_FRACTION
  const tail = L.polyline([], {
    color,
    weight: 5,
    opacity: 0.95,
    interactive: false,
  })
  const dot = L.circleMarker(points[0], {
    radius: 5,
    color: '#fff',
    weight: 2,
    fillColor: color,
    fillOpacity: 1,
    interactive: false,
  })

  function moveTo(head) {
    tail.setLatLngs(tailPoints(points, travelled, head, tailLength))
    dot.setLatLng(positionAt(points, travelled, head).latLng)
  }

  if (stillPlease.matches) {
    moveTo(total * 0.25) // Parked partway round, but still pointing somewhere
    return [tail, dot]
  }

  let origin = null
  function frame(now) {
    origin ??= now
    moveTo((((now - origin) % ROUTE_LOOP_MS) / ROUTE_LOOP_MS) * total)
    routeFrame = requestAnimationFrame(frame)
  }
  routeFrame = requestAnimationFrame(frame)

  return [tail, dot]
}

function fadedLine(points, color) {
  // Oldest stretch faint, newest solid, so time still reads in a screenshot,
  // where the running dot shows as nothing at all
  const size = Math.max(
    1,
    Math.ceil((points.length - 1) / ROUTE_FADE_SEGMENTS),
  )
  const lines = []
  for (let start = 0; start < points.length - 1; start += size) {
    const progress = start / (points.length - 1)
    lines.push(
      // One point of overlap, otherwise the chunks render with gaps between them
      L.polyline(points.slice(start, start + size + 1), {
        renderer: routeBaseRenderer,
        color,
        weight: 3,
        opacity: 0.35 + 0.55 * progress,
      }),
    )
  }
  return lines
}

// A dot on every reported position, so the route reads as the readings it
// actually is rather than as a smooth path. Carries the same fade as the line
// so the two agree about which end is older.
function locationDots(points, color) {
  const span = points.length - 1 || 1
  return points.map((point, index) =>
    L.circleMarker(point, {
      renderer: routeBaseRenderer,
      radius: ROUTE_POINT_RADIUS,
      color: '#fff',
      weight: 1,
      opacity: 0.5 + 0.35 * (index / span),
      fillColor: color,
      fillOpacity: 0.45 + 0.5 * (index / span),
      interactive: false, // Never swallow a click meant for the map
    }),
  )
}

async function showRoute(tag, name, color, start, end, statusElement) {
  statusElement.textContent = 'Loading…'
  let route
  try {
    route = await fetchRoute(tag, start, end)
  }
  catch (error) {
    statusElement.textContent
      = error instanceof UnauthorizedError
        ? 'Session expired — reload to log in again.'
        : 'Could not load the route.'
    return
  }

  clearRoute()

  if (!route.count) {
    statusElement.textContent = 'No locations in that range.'
    return
  }

  const points = route.points.map(point => [
    Number(point.latitude),
    Number(point.longitude),
  ])
  const last = points.length - 1
  routeLayer = L.layerGroup([
    ...fadedLine(points, color),
    ...locationDots(points, color),
    ...runningDot(points, color),
    endpointMarker(
      points[0],
      '#16a34a',
      name,
      'Start',
      route.points[0].timestamp,
    ),
    endpointMarker(
      points[last],
      '#dc2626',
      name,
      'End',
      route.points[last].timestamp,
    ),
  ]).addTo(map)
  map.fitBounds(points, { paddingBottomRight: [250, 0] })

  statusElement.textContent = route.truncated
    ? `${route.count} points (capped — narrow the range to see the rest)`
    : `${route.count} points`
}

function setLoadingText(text) {
  document.getElementById('loading-text').textContent = text
}

function setLoading(visible) {
  if (visible) {
    setLoadingText('Retrieving tags...')
  }
  document.getElementById('loading').classList.toggle('hidden', !visible)
}

async function loadMap() {
  setLoading(true)
  try {
    await loadMapContent()
  }
  finally {
    setLoading(false)
  }
}

async function loadMapContent() {
  const locations = await fetchTagsForMap((done, total) =>
    setLoadingText(`Retrieving tag ${Math.min(done + 1, total)}/${total}`),
  )
  const seen = new Set()
  const markersByTag = {}
  const schedulesByTag = {}
  const locksByTag = {}
  const placesByTag = {}
  const colorByTag = Object.fromEntries(
    locations.map(loc => [loc.tag, tagColor(loc.colorIndex)]),
  )
  const hueByTag = Object.fromEntries(
    locations.map(loc => [loc.tag, tagHue(loc.colorIndex)]),
  )

  locations.forEach((loc) => {
    placesByTag[loc.tag] = loc.safePlaces
    locksByTag[loc.tag] = loc.locks
    schedulesByTag[loc.tag] = loc.locks.flatMap(lock =>
      lock.schedules.map(s => ({
        ...s,
        latitude: lock.latitude,
        longitude: lock.longitude,
        // A lock without an area relies on the tag's safe places alone
        hasArea: lock.radius !== null,
      })),
    )
  })

  locations.forEach((loc) => {
    let lat = Number(loc.latitude)
    let lng = Number(loc.longitude)
    const key = `${lat},${lng}`
    if (seen.has(key)) {
      lat += (Math.random() - 0.5) * 0.0002
      lng += (Math.random() - 0.5) * 0.0002
    }
    seen.add(key)
    const icon = createTagIcon(
      colorByTag[loc.tag],
      hueByTag[loc.tag],
      loc.emoji,
    )
    const marker = L.marker([lat, lng], { icon })
      .addTo(map)
      .bindPopup(
        `<b>${escapeHtml(loc.name)}</b><br>${escapeHtml(localTime(loc.timestamp))}<br>
         <a href="https://www.google.com/maps?q=${lat},${lng}" target="_blank">
           View on Google Maps
         </a>`,
      )
      // bindPopup opens it on click first; zoomToTag closes it again before
      // anything is drawn and reopens it on landing
      .on('click', () => zoomToTag(marker))
    markersByTag[loc.name] = marker
  })

  const bounds = locations.map(loc => [
    Number(loc.latitude),
    Number(loc.longitude),
  ])
  // The opening view and the reset button must agree, so there is one of it
  function showAllTags() {
    if (!bounds.length)
      return
    // Flies like a tag or a safe place does, and on the first load it
    // zooms in from the whole world
    map.flyToBounds(bounds, {
      paddingTopLeft: [60, 60],
      paddingBottomRight: [sidebarWidth() + 60, 60],
      duration: 1,
    })
  }

  // Back to how the map opened: every tag in view, nothing selected
  function resetView() {
    clearRoute()
    clearLockArea()
    clearPlaces()
    map.closePopup()
    sidebar
      .querySelectorAll('.tag-schedules.visible')
      .forEach(panel => panel.classList.remove('visible'))
    sidebar
      .querySelectorAll('.schedule-pin.active')
      .forEach(pin => pin.classList.remove('active'))
    sidebar.querySelectorAll('.route-status').forEach((status) => {
      status.textContent = ''
    })
    showAllTags()
  }

  document.getElementById('show-all').addEventListener('click', resetView)
  document.getElementById('logout').addEventListener('click', async () => {
    try {
      await logout()
    }
    catch {
      return // still logged in, so stay on the map
    }
    // Starting over is the simplest way to drop every tag, marker and timer
    // the session loaded; with no session the page lands on the login form
    window.location.reload()
  })
  showAllTags()

  const today = new Date()
  const defaultEnd = isoDate(today)
  const defaultStart = isoDate(
    new Date(today.getTime() - 7 * 24 * 60 * 60 * 1000),
  )

  sidebar.innerHTML = locations
    .map((loc) => {
      const schedules = (schedulesByTag[loc.tag] || [])
        .slice()
        .sort(
          (a, b) => a.day - b.day || a.start_time.localeCompare(b.start_time),
        )
      const schedulesHtml = schedules.length
        ? schedules
            .map((s) => {
              return `<div class="tag-schedule">
      <span>${escapeHtml(`${daysOfWeek[s.day]} ${withoutSeconds(s.start_time)} - ${withoutSeconds(s.end_time)}`)}</span>
      ${
        s.hasArea
          ? `<button type="button" class="schedule-pin" data-lock="${s.lock}" title="Show this lock's area">📍</button>
             <span class="schedule-safe-places plus-safe-places" title="Outside the area is fine too, inside the tag's active safe places"
               ${(placesByTag[loc.tag] || []).some(place => place.active) ? '' : 'hidden'}>+ safe places</span>`
          : '<span class="schedule-safe-places" title="No area: only the tag\'s active safe places count">safe places</span>'
      }
    </div>`
            })
            .join('')
        : ''
      return `<div class="tag-row" data-tag="${escapeHtml(loc.name)}" data-tag-id="${escapeHtml(loc.tag)}" style="background:${colorByTag[loc.tag]}33;">
        <div class="tag-head">${
          loc.emoji
            ? `<span class="tag-emoji tag-emoji-row" style="--hue:${hueByTag[loc.tag]}">${escapeHtml(loc.emoji)}</span>`
            : `<span class="tag-dot" style="background:${colorByTag[loc.tag]}"></span>`
        }<span class="tag-name">${escapeHtml(loc.name)}</span>${batteryIconSvg(loc.battery)}<span class="tag-time">(${timeSince(loc.timestamp)})</span></div>
        <div class="tag-schedules">${schedulesHtml}
          <div class="tag-schedules-edit"><a href="${window.location.origin}/admin/locks/lock/?tag__name=${encodeURIComponent(loc.name)}">edit lock schedules</a></div>
          ${placesHtml(loc, placesByTag[loc.tag] || [], colorByTag[loc.tag])}
          <div class="tag-route">
            <div class="tag-route-title">Past route</div>
            <label>from <input type="date" class="route-start" value="${defaultStart}" max="${defaultEnd}"></label>
            <label>to <input type="date" class="route-end" value="${defaultEnd}" max="${defaultEnd}"></label>
            <div class="tag-route-buttons">
              <button type="button" class="route-show">Show</button>
              <button type="button" class="route-clear">Clear</button>
            </div>
            <div class="route-status"></div>
          </div>
        </div>
      </div>`
    })
    .join('')

  sidebar.querySelectorAll('.tag-row').forEach((row) => {
    const name = row.getAttribute('data-tag')
    const tagId = row.getAttribute('data-tag-id')
    const routePanel = row.querySelector('.tag-route')
    const placesPanel = row.querySelector('.tag-places')
    const places = placesByTag[tagId] || []
    const status = routePanel.querySelector('.route-status')

    row.addEventListener('click', () => {
      const alreadyOpen = row
        .querySelector('.tag-schedules')
        .classList
        .contains('visible')
      sidebar
        .querySelectorAll('.tag-schedules')
        .forEach(s => s.classList.remove('visible'))
      row.querySelector('.tag-schedules').classList.add('visible')

      // Opening a different tag drops the route still on screen, so the line
      // on the map always belongs to the tag whose panel is open
      if (!alreadyOpen) {
        clearRoute()
        clearLockArea()
        clearPlaces()
        sidebar
          .querySelectorAll('.schedule-pin.active')
          .forEach(pin => pin.classList.remove('active'))
        status.textContent = ''
      }

      const marker = markersByTag[name]
      if (marker)
        zoomToTag(marker)
    })

    row.querySelectorAll('.schedule-pin').forEach((pin) => {
      pin.addEventListener('click', (event) => {
        // Otherwise the row handler fires too and snaps the view back
        event.stopPropagation()
        const lock = (locksByTag[tagId] || []).find(
          candidate => String(candidate.id) === pin.dataset.lock,
        )
        if (!lock)
          return
        const wasOpenedByThisPin = pin === lockAreaPin
        clearLockArea()
        sidebar
          .querySelectorAll('.schedule-pin.active')
          .forEach(other => other.classList.remove('active'))

        // Clicking the pin that opened the area puts it away; any other pin
        // shows its lock and lights every pin sharing that lock
        if (!wasOpenedByThisPin) {
          showLockArea(
            lock,
            name,
            colorByTag[tagId],
            places.some(place => place.active),
          )
          lockAreaPin = pin
          row
            .querySelectorAll(`.schedule-pin[data-lock="${pin.dataset.lock}"]`)
            .forEach(sibling => sibling.classList.add('active'))
        }
      })
    })

    // Same as the route controls: a click here is about places, not the tag
    placesPanel.addEventListener('click', event => event.stopPropagation())

    placesPanel.querySelector('.places-toggle')?.addEventListener('click', (event) => {
      if (placesTag === tagId) {
        clearPlaces()
        return
      }
      showPlaces(tagId, places, name, colorByTag[tagId])
      event.currentTarget.textContent = 'Hide'
    })

    placesPanel.querySelectorAll('.place-active input').forEach((tick) => {
      tick.addEventListener('change', async () => {
        const place = places.find(candidate => String(candidate.id) === tick.dataset.place)
        const active = tick.checked
        const wrapper = tick.parentElement
        // One save at a time, and nothing to click twice while it is on its way
        tick.disabled = true
        try {
          await setSafePlaceActive(place.id, active)
          place.active = active
          wrapper.title = 'Active'
          // The lock lines say whether safe places count, so they follow
          const anyActive = places.some(candidate => candidate.active)
          row.querySelectorAll('.plus-safe-places').forEach((chip) => {
            chip.hidden = !anyActive
          })
        }
        catch (error) {
          // Back to what the server still has
          tick.checked = place.active
          wrapper.title
            = error instanceof UnauthorizedError
              ? 'Not allowed — or the session expired; reload to log in again'
              : 'Could not save, try again'
        }
        finally {
          tick.disabled = false
        }
      })
    })

    placesPanel.querySelectorAll('.place-row').forEach((placeRow) => {
      placeRow.addEventListener('click', () => {
        // Only this place is framed: framing them all first would start a
        // second zoom that this one then has to fight
        if (placesTag !== tagId) {
          showPlaces(tagId, places, name, colorByTag[tagId], { fit: false })
          placesPanel.querySelector('.places-toggle').textContent = 'Hide'
        }
        const circle = placeCircles[placeRow.dataset.place]
        if (!circle)
          return
        map.closePopup()
        // Opened mid-zoom, the popup pans the map to fit itself from wherever
        // the animation happens to be, which knocks the circle off centre
        map.once('moveend', () => circle.openPopup())
        fitPlace(circle.getBounds())
      })
    })

    // The row click zooms to the latest position, which would fight with
    // picking dates, so the controls keep their clicks to themselves
    routePanel.addEventListener('click', event => event.stopPropagation())

    routePanel.querySelector('.route-show').addEventListener('click', () => {
      showRoute(
        tagId,
        name,
        colorByTag[tagId],
        routePanel.querySelector('.route-start').value,
        routePanel.querySelector('.route-end').value,
        status,
      )
    })

    routePanel.querySelector('.route-clear').addEventListener('click', () => {
      clearRoute()
      status.textContent = ''
    })
  })

  sidebar.parentElement.classList.remove('hidden')
  // Only measurable once the sidebar is on screen and has a width
  fitTagRows()
}

// The sidebar is a share of the window, so a resize changes what fits
window.addEventListener('resize', fitTagRows)

loadMap().catch((error) => {
  if (error instanceof UnauthorizedError) {
    showLoginPage()
  }
})
