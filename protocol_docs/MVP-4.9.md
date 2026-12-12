# MVP 4.9 — Tier 10.6 Anomaly detection

TrafficMonitor observes attempted messages in caller-defined equal-duration intervals.
Call observe(source, payload, error=False), then tick() to obtain counts and alerts.
Metrics: message count, total bytes, error count and maximum tracked per-source count.
After warmup, each metric is compared with the preceding accepted rolling window:
alert when x > mean + sigma * population standard deviation. Integer arithmetic
avoids floating-point rounding. Zero variance flags any increase. Alerted intervals
are excluded from training; reset_baseline() permits explicit workload adaptation.
Source tracking is bounded; overflow raises source_capacity and peak_source is then
only a lower bound. Total counts remain accurate. Invalid observations do not mutate
state. Empty intervals are valid samples. The monitor is single-threaded, in-memory,
not a classifier of malicious intent, and does not automatically block traffic.
Warmup can be contaminated; legitimate changes can cause persistent alerts. It detects
high-side interval aggregates, not low-rate attacks or individual packet signatures.
Run python anomaly_detection.py and python -m unittest discover -s tests -v.
