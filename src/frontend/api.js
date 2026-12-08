export class UnauthorizedError extends Error {
  constructor() {
    super('Unauthorized')
    this.name = 'UnauthorizedError'
  }
}

async function requestJson(path) {
  const response = await fetch(`${window.location.origin}${path}`, {
    credentials: 'same-origin', // send session cookie automatically
  })

  if (response.status === 401 || response.status === 403)
    throw new UnauthorizedError()

  if (!response.ok)
    throw new Error('Network response was not ok')

  return response.json()
}

export async function setCredentials(username, password) {
  // Exchange username/password for a session cookie — password hashing happens once only
  const csrfToken = await getCsrfToken()
  const response = await fetch(`${window.location.origin}/api/account/login/`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': csrfToken,
    },
    body: JSON.stringify({ username, password }),
  })
  if (response.status === 401 || response.status === 403)
    throw new UnauthorizedError()
  if (!response.ok)
    throw new Error('Login failed')
}

export async function logout() {
  // The session cookie is HttpOnly, so only the server can end the session
  const csrfToken = await getCsrfToken()
  const response = await fetch(`${window.location.origin}/api/account/logout/`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'X-CSRFToken': csrfToken },
  })
  if (!response.ok)
    throw new Error('Logout failed')
}

async function getCsrfToken() {
  // The login endpoint's GET hands out the csrftoken cookie
  await fetch(`${window.location.origin}/api/account/login/`, {
    method: 'GET',
    credentials: 'same-origin',
  })
  // Read from cookie
  const match = document.cookie.match(/csrftoken=([^;]+)/)
  return match ? match[1] : ''
}

export function fetchTags() {
  return requestJson('/api/locations/tags/')
}

export function fetchLatestLocation(uuid) {
  return requestJson(`/api/locations/latest/${uuid}`)
}

// Everything the map shows about each tag. A tag's location, locks and safe
// places are fetched together rather than one round after another, and it only
// counts as done for the progress once all three are back.
export function fetchTagsForMap(onProgress = () => {}) {
  return fetchTags()
    .then((tags) => {
      // Colour follows this order, so index by age: a new tag appends rather
      // than shifting the colour of every tag already on the map. The index is
      // taken before any fetch can fail, or a 404 would renumber the rest.
      const oldestFirst = [...tags].sort((a, b) =>
        a.created.localeCompare(b.created),
      )
      let done = 0
      onProgress(done, oldestFirst.length)
      const tagPromises = oldestFirst.map((tag, index) =>
        Promise.all([
          fetchLatestLocation(tag.id).catch(() => null), // Skip if fetch fails (e.g., 404)
          fetchLocks(tag.id),
          fetchSafePlaces(tag.id),
        ])
          .then(([location, locks, safePlaces]) =>
            location
              ? {
                  tag: location.tag,
                  name: tag.name,
                  emoji: tag.emoji,
                  colorIndex: index,
                  longitude: location.longitude,
                  latitude: location.latitude,
                  timestamp: location.timestamp,
                  battery: location.battery,
                  locks,
                  safePlaces,
                }
              : null,
          )
          .finally(() => onProgress(++done, oldestFirst.length)),
      )
      return Promise.all(tagPromises)
    })
    .then(locations => locations.filter(loc => loc !== null))
}

export function fetchRoute(uuid, start, end) {
  const params = new URLSearchParams()
  if (start)
    params.set('start', start)
  if (end)
    params.set('end', end)
  const query = params.toString()
  return requestJson(`/api/locations/route/${uuid}${query ? `?${query}` : ''}`)
}

export function fetchLocks(uuid) {
  return requestJson(`/api/locks/${uuid}?status=active`)
}

export function fetchSafePlaces(uuid) {
  return requestJson(`/api/safe-places/${uuid}`)
}

// Ticks or unticks whether a safe place is active. Anyone who can see the tag
// may; for anyone else the place is not found.
export async function setSafePlaceActive(id, active) {
  const csrfToken = await getCsrfToken()
  const response = await fetch(
    `${window.location.origin}/api/safe-places/place/${id}`,
    {
      method: 'PATCH',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrfToken,
      },
      body: JSON.stringify({ active }),
    },
  )
  if (response.status === 401 || response.status === 403)
    throw new UnauthorizedError()
  if (!response.ok)
    throw new Error('Could not save')
  return response.json()
}
