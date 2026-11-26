import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand

from locations.models import Tag
from places.learning import learn_all_places, learn_places

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)


class Command(BaseCommand):
    help = "Learns the safe places of every tag that has them enabled"

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument(
            "--tag", help="Only this tag, by name, even if it is not enabled"
        )
        group.add_argument(
            "--loop",
            action="store_true",
            help="Keep relearning every PLACES_LEARN_EVERY_HOURS, as a service",
        )

    def handle(self, *args, **options):
        if options["loop"]:
            while True:
                learn_all_places()
                time.sleep(settings.PLACES_LEARN_EVERY_HOURS * 3600)

        tags = (
            Tag.objects.filter(name=options["tag"])
            if options["tag"]
            else Tag.objects.filter(places_enabled=True)
        )
        for tag in tags:
            places = learn_places(tag)
            self.stdout.write(f"{tag.name}: {len(places)} place(s)")
            for place in places:
                self.stdout.write(
                    f"  {place.label or '-'} {place.source} {place.radius}m "
                    f"{place.hours_spent}h over {place.days_seen} days "
                    f"{place.google_maps_url}"
                )
