# Incident Report: Peak-Hour 503s

During Tuesday's batch onboarding of 18 repositories, the API began returning 503 errors and indexing workers stalled.
On-call engineer suspected the Redis cache was evicting session keys, causing auth middleware to retry.