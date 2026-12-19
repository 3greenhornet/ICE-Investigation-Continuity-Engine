# Incident: Windows Sidecar Locking

On Windows 11, the `dhriti` daemon logs `sqlite3.OperationalError: database is locked` during bursty prompt parking.
Engineer suspected the main ledger triggers were blocking writes.