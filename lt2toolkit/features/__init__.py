"""The features, in tab order. A new feature: a module here with a lt2toolkit.feature.Feature subclass, and its class
in this list (Settings stays last)."""
from .gps import GPS
from .settings import SettingsFeature

FEATURES = [GPS, SettingsFeature]
