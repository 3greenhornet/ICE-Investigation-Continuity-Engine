# Incident: Slow Vector Index Restore

After a routine container restart, `repointel` took 18 minutes to become ready.
Infra team suspected slow NFS disk reads when loading `.npy` files.