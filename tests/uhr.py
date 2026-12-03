"""A2158: die Uhr verstellen – alle Uhr-Quellen der AMW in Python gehen um `versatz` Sekunden vor (time.time, time.gmtime(),
time.localtime(), time.strftime ohne Zeitpunkt, datetime.datetime.now/utcnow/today, datetime.date.today, db.jetzt). Damit zeigt ein
Test an festem Bestand, welche Teile einer Ansicht an der Uhr hängen. Nicht verstellt: SQL mit 'now' (Datenbank) – siehe test_stand_zeit.

    with Uhr(3600):            # eine Stunde später
        ...
"""
import datetime as _dt
import sys
import time as _time
from unittest import mock

_echt_time = _time.time
_echt_gmtime = _time.gmtime
_echt_localtime = _time.localtime
_echt_strftime = _time.strftime
_EchtDatetime = _dt.datetime
_EchtDate = _dt.date


class Uhr:
    def __init__(self, versatz: float):
        self.versatz = versatz
        self._patches = []

    def __enter__(self):
        v = self.versatz

        def zeit():
            return _echt_time() + v

        def gmtime(s=None):
            return _echt_gmtime(zeit() if s is None else s)

        def localtime(s=None):
            return _echt_localtime(zeit() if s is None else s)

        def strftime(fmt, t=None):
            return _echt_strftime(fmt, localtime() if t is None else t)

        class Datetime(_EchtDatetime):
            @classmethod
            def now(cls, tz=None):
                return _EchtDatetime.fromtimestamp(zeit(), tz)

            @classmethod
            def utcnow(cls):
                return _EchtDatetime.fromtimestamp(zeit(), _dt.timezone.utc).replace(tzinfo=None)

            @classmethod
            def today(cls):
                return _EchtDatetime.fromtimestamp(zeit())

        class Date(_EchtDate):
            @classmethod
            def today(cls):
                return _EchtDate.fromtimestamp(zeit())

        self._patches = [mock.patch.object(_time, "time", zeit), mock.patch.object(_time, "gmtime", gmtime),
                         mock.patch.object(_time, "localtime", localtime), mock.patch.object(_time, "strftime", strftime),
                         mock.patch.object(_dt, "datetime", Datetime), mock.patch.object(_dt, "date", Date)]
        for name, modul in list(sys.modules.items()):     # „from datetime import datetime“ in amw-Modulen
            if not name.startswith("amw") or modul is None:
                continue
            for attr, ersatz in (("datetime", Datetime), ("date", Date)):
                if getattr(modul, attr, None) is (_EchtDatetime if attr == "datetime" else _EchtDate):
                    self._patches.append(mock.patch.object(modul, attr, ersatz))
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *_):
        for p in reversed(self._patches):
            p.stop()
        self._patches = []
