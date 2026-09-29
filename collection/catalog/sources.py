"""Registry of catalogue sources, keyed by the name used on the command line."""

from .prestashop import Kibook
from .shopify import MilkyWay

SOURCES = {cls.key: cls for cls in (MilkyWay, Kibook)}
