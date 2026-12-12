"""What a feature (one tab) provides. Add a feature: a module in lt2toolkit/features/ with a Feature subclass, and
its class in features.FEATURES. The window gives every tab an equal share of the tab strip."""


class Context:
    """What the app offers a feature."""

    def __init__(self, settings, version, notify, show_tab, set_badge, quit_app, args, set_theme=None):
        self.settings = settings          # lt2toolkit.settings.Settings (register your defaults in __init__)
        self.version = version            # "0.6.0", or "dev" from source
        self.notify = notify              # notify(title, text): draw attention (Dock bounce / taskbar flash)
        self.show_tab = show_tab          # show_tab(feature_id): bring the window up on that tab
        self.set_badge = set_badge        # set_badge(feature_id, on): a dot on that tab
        self.quit = quit_app              # quit_app(): stop every feature and exit
        self.args = args                  # command-line options (argparse.Namespace)
        self.set_theme = set_theme        # set_theme(name): restyle the app and the overlays ("day", "night", ...)


class Feature:
    id = ""             # stable key (settings, the remembered tab)
    title = ""          # tab label
    icon = ""           # a name in lt2toolkit/icons.py SVG
    defaults = {}       # settings keys and defaults this feature uses

    def __init__(self, ctx):
        self.ctx = ctx
        if self.defaults:
            ctx.settings.register(self.defaults)

    def page(self):
        """The tab's QWidget (built once, when the window is)."""
        raise NotImplementedError

    def start(self):
        """Start background work (called once the window exists)."""

    def tick(self):
        """30 times a second on the UI thread, while the app runs (window open or not)."""

    def stop(self):
        """Quit: release anything held (keys, files). The app exits right after."""

    def dock_actions(self, menu):
        """Add quick switches to the Dock icon's menu (QMenu; macOS)."""
