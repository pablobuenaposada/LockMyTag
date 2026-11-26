import logging

from django.core.management.base import BaseCommand

from locations.models import Tag
from safe_places.learning import learn_places

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Learns the safe places of every tag"

    def add_arguments(self, parser):
        parser.add_argument("--tag", help="Only this tag, by name")

    def handle(self, *args, **options):
        tags = (
            Tag.objects.filter(name=options["tag"])
            if options["tag"]
            else Tag.objects.all()
        )
        for tag in tags:
            places = learn_places(tag)
            logger.info(f"Tag {tag.name}: {len(places)} safe place(s)")
            for place in places:
                logger.info(
                    f"  {place.label or '-'} {place.source} {place.radius}m "
                    f"{place.hours_spent}h over {place.days_seen} days "
                    f"{place.google_maps_url}"
                )
