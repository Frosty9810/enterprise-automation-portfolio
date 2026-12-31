# Held-out record selection

Freeze this selection before downloading Census or ECB values or running a retrieval method. This is a purposive edge-case cohort. It cannot estimate the accuracy of a model on an agency's full collection.

| Publisher | Native grain | Predeclared keys | Reason |
| --- | --- | --- | --- |
| U.S. Department of the Treasury, USAspending | One top-tier agency code | All five existing portfolio codes `012`, `068`, `069`, `089`, `097` | Preserve the leading zero and distinguish government agencies with similar names. |
| U.S. Census Bureau | One state or state equivalent | `02`, `06`, `11`, `15`, `72`, `78` | Two noncontiguous states, one contiguous state, the federal district and two Caribbean island areas. Preserve the two-digit FIPS code as text. |
| European Central Bank | One daily reference exchange rate by currency and date | All observations for GBP, JPY and USD on 2025-01-06 and 2025-06-30 | Two separated business days, three currencies and different decimal scales. Preserve each quoted value and its direction as units of the named currency per euro. |

Expected cohort size is 17. A missing or duplicate key is a build failure. The separately frozen USGS benchmark remains the development domain. This cohort contains no USGS observations or documents. Do not fit retrieval weights or thresholds using held-out records, labels or results.
