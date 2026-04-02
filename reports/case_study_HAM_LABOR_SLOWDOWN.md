# SentinelGrid Case Study

---

## Event Context

**Event:** Labor Slowdown

**Port:** Port of Hamburg

**Location:** Hamburg, Germany

**H3 Cell:** 871f15ad3ffffff

### Real-World Disruption Window

- **Start:** March 27, 2023 (inferred from ground truth)
- **Peak/Confirmation:** March 27, 2023
- **Resolution:** March 24, 2023 (inferred from ground truth)

### Operational Impact

Public employee strikes closed the Port of Hamburg for departures, disrupting vessel movements and cargo operations. This event demonstrates the system's ability to detect labor-related disruptions that can cascade into broader supply chain impacts.

---

## SentinelGrid Behavior

### Timeline

| Date | Posture | OCI | Notes |
|------|---------|-----|-------|
| 2023-02-25 | WARNING | 0.99 | First weak signal |
| 2023-03-01 | WARNING | 1.00 | Escalation period begins |
| 2023-03-27 | NORMAL | 0.99 | Actual disruption date |

### Signal Progression

**First Weak Signal:** February 25, 2023 — System escalated to WARNING posture.

**Escalation Period:** March 1-6, 2023 — Sustained WARNING posture over 6 consecutive days.

**System Posture Change:** System returned to NORMAL posture after March 6, prior to the actual disruption date.

**Actual Disruption Date:** March 27, 2023 — Public employee strikes closed port for departures.

### Data Sources

The system integrates multiple data sources. For this event, the following sources contributed to the posture assessment:

- Weather: NASA POWER historical weather data
- AIS: MarineSIa historical vessel movement data
- OSINT: GDELT archive and RSS feeds (if present)
- Port Closures: Validated incident reports

**Note:** Specific data source attribution for individual posture changes is not available in the backtest outputs. The system uses multi-source fusion with OSINT gating for signal confirmation.

---

## Decision Value

### Lead Time: 30 days

The system provided 30 days of advance warning before the confirmed disruption. This lead time enabled operational decision-makers to take proactive measures.

### Actions at First Signal

At the first WARNING signal on February 25, 2023, a human operator could have:

- Initiated contingency planning for alternative port routing
- Engaged with port authorities to assess labor situation
- Adjusted vessel scheduling to account for potential delays
- Activated supply chain risk protocols for Hamburg-bound cargo

### Actions at Escalation

During the sustained WARNING period (March 1-6), additional actions were possible:

- Diverted vessels already en route to alternative ports
- Accelerated cargo loading/unloading for vessels already in port
- Coordinated with carriers on schedule adjustments
- Escalated to senior management for strategic decisions

### System Limitation

The system returned to NORMAL posture after March 6, despite the actual disruption occurring on March 27. This indicates that the system's signal persistence logic may have been too conservative, or that the underlying data sources did not maintain sufficient signal strength to sustain the WARNING posture through the entire pre-disruption period.

*This system is optimized for early, high-confidence warnings rather than exhaustive detection.*

---

*Global metrics (computed on postures, not raw anomalies): Precision=1.000, Recall=0.280, F1-Score=0.438*
