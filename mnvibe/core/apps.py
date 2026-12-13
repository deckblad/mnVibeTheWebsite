from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "mnvibe.core"
    label = "core"

    def ready(self):
        from . import problems, signals

        signals.connect()
        problems.watch_forms()  # form errors and failed sign-ins for the back office's Problems list
