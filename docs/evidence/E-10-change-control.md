# Evidence E-10: Change-control record (scenario S6 and the initial release)

Generated 2026-12-03T17:00:41+00:00 by `scripts/run_evidence.py` (Python 3.13.18, Linux). Synthetic data only.

| # | When | Actor | Event | Object | Detail |
|---:|---|---|---|---|---|
| 23 | 2026-12-03T17:00:40 | u-admin | release_created | release:REL-66213f1dd3 | {"conflict_recall": 1.0, "item_precision": 1.0, "ungrounded_count": 0, "meets_thresholds": 1, "rules_version": "chk-1.0+esc-53606934"} |
| 24 | 2026-12-03T17:00:40 | u-admin | release_approved | release:REL-66213f1dd3 | {"rules_version": "chk-1.0+esc-53606934"} |
| 64 | 2026-12-03T17:00:40 | u-admin | release_created | release:REL-b3624a8780 | {"conflict_recall": 0.0, "item_precision": 0.0, "ungrounded_count": 0, "meets_thresholds": 0, "rules_version": "chk-1.0+esc-53606934"} |
| 65 | 2026-12-03T17:00:40 | u-admin | release_approval_refused | release:REL-b3624a8780 | {"conflict_recall": 0.0, "item_precision": 0.0, "ungrounded_count": 0} |
| 66 | 2026-12-03T17:00:40 | u-admin | config_change | config:escalation_list | {"terms added": ["lien"]} |
| 67 | 2026-12-03T17:00:40 | u-admin | release_retired | release:REL-66213f1dd3 | {"reason": "escalation list changed; rules version is now chk-1.0+esc-36e30cbd"} |
| 71 | 2026-12-03T17:00:41 | u-admin | release_created | release:REL-23d3424e45 | {"conflict_recall": 1.0, "item_precision": 1.0, "ungrounded_count": 0, "meets_thresholds": 1, "rules_version": "chk-1.0+esc-36e30cbd"} |
| 72 | 2026-12-03T17:00:41 | u-admin | release_approved | release:REL-23d3424e45 | {"rules_version": "chk-1.0+esc-36e30cbd"} |

## Releases

| Release | Provider | Model | Prompt | Rules | Conflict recall | Item precision | Ungrounded | Approved | Active |
|---|---|---|---|---|---:|---:|---:|---|---|
| REL-66213f1dd3 | local-rules | local-rules-1.0 | extract-v1 | chk-1.0+esc-53606934 | 1.0 | 1.0 | 0 | u-admin | no |
| REL-b3624a8780 | null | null-0 | extract-v1 | chk-1.0+esc-53606934 | 0.0 | 0.0 | 0 | refused/none | no |
| REL-23d3424e45 | local-rules | local-rules-1.0 | extract-v1 | chk-1.0+esc-36e30cbd | 1.0 | 1.0 | 0 | u-admin | yes |
