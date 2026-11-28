# Acceptance Criteria
- Inspect fast_flights / Google Flights ds:1 payload structure in tracker/flights.py for itineraries where k[1] has alternate price slots or price=None (extract price if present elsewhere in k / k[1], and distinguish truly unpriced vs parseable).
- Ensure tracker/flights.py and tracker/tracker.py do not silently discard unpriced/missing-price itineraries without recording/surfacing diagnostics (or keeping observable telemetry) while preserving valid priced observations in obs.
- Add focused unit tests in tests/ covering ds:1 price extraction and unpriced-fare handling.
