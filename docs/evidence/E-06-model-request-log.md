# Evidence E-06: Model request log

Generated 2026-12-03T17:00:41+00:00 by `scripts/run_evidence.py` (Python 3.13.18, Linux). Synthetic data only.

9 provider calls were made during S1-S8. Every captured request contains only these top-level fields: matter_ref, output_schema, pages, prompt_version.

The matter is identified only by an opaque reference (`MREF-...`), never by matter id or client record. The hosted-model adapter (`providers/anthropic.py`) is tested with a mocked HTTP transport in `tests/test_extraction.py::test_anthropic_adapter_sends_only_permitted_fields`; it was not called against the live API in this evidence run because no API key was configured.

| When | Run | Provider | Endpoint | Outcome | matter_ref | prompt | pages |
|---|---|---|---|---|---|---|---:|
| 2026-12-03T17:00:40 | RUN-3a26375407 | local-rules | local://rules (no network) | ok (attempt 1) | MREF-2773f3c6052e | extract-v1 | 1 |
| 2026-12-03T17:00:40 | RUN-6c37ebd15c | local-rules | local://rules (no network) | ok (attempt 1) | MREF-7105bf9b2380 | extract-v1 | 1 |
| 2026-12-03T17:00:40 | RUN-6258e463c6 | local-rules | local://rules (no network) | ok (attempt 1) | MREF-feeeab83b6ed | extract-v1 | 1 |
| 2026-12-03T17:00:41 | RUN-bf2cb6ba71 | local-rules | local://rules (no network) | ok (attempt 1) | MREF-7105bf9b2380 | extract-v1 | 1 |
| 2026-12-03T17:00:41 | RUN-5c11509f57 | local-rules | local://rules (no network) | ok (attempt 1) | MREF-e0a628e65277 | extract-v1 | 1 |
| 2026-12-03T17:00:41 | RUN-e37abd2618 | local-rules | local://forced-timeout | timeout (attempt 1) | MREF-7105bf9b2380 | extract-v1 | 1 |
| 2026-12-03T17:00:41 | RUN-e37abd2618 | local-rules | local://forced-timeout | timeout (attempt 2) | MREF-7105bf9b2380 | extract-v1 | 1 |
| 2026-12-03T17:00:41 | RUN-066ce4e986 | local-rules | local://malformed | ok (attempt 1) | MREF-7105bf9b2380 | extract-v1 | 1 |
| 2026-12-03T17:00:41 | RUN-2a110ff640 | local-rules | local://rules (no network) | ok (attempt 1) | MREF-7105bf9b2380 | extract-v1 | 1 |

Sample captured request (first call):

```json
{
  "matter_ref": "MREF-2773f3c6052e",
  "output_schema": "(candidate JSON schema, omitted here)",
  "pages": [
    {
      "page": 1,
      "text": "SYNTHETIC DOCUMENT - FOR TESTING ONLY\nFrom: Coastal Imaging Center (synthetic)\nTo: Harbor Point Injury Law (synthetic)\nDate: 2026-11-18\nRe: Patient Dana Whitfield\nDate of incident: 2026-02-20\n\nRADIOLOGY VISIT SUMMARY\n\nFirst visit: 2026-03-14\nStudy: MRI, cervical spine, without contrast.\nOrdering provider: Dr. R. Valdez (synthetic).\n\nPatient first seen on March 14, 2026 for neck pain following a rear-end collision.\nThe radiologist's final signed report has not been sent to your office yet.\nImages on disc will be mailed separately after the records fee is paid.\n\nContact the records desk at 555-0142 with questions."
    }
  ],
  "prompt_version": "extract-v1"
}
```
