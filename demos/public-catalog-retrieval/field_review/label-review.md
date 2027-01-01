# Second-reader check of the 24 new requests

I checked the proposed answer labels against the bytes and the release's explicit record index before any new retrieval policy ran. All six native file SHA-256 digests matched. The author and this reviewer are separate Codex workers. The benchmark is a designed exercise. Each question supplies the requested field and identifying context.

| Publisher | Four supported values independently traced | Four missing facts verified against the indexed material |
| --- | --- | --- |
| U.S. Census Bureau | 48 maps to Texas, Arkansas to AR, FL to GNIS `00294478`, and New Mexico to FIPS `35`. All identifiers are text. | The statewide crosswalk has four columns. It gives no Texas land area, Arkansas code adoption date, Florida GNIS history for 1950, or Albuquerque city GNIS. |
| World Bank | Kenya region `SSF`, Japan income group `High income`, Kenya lending label `Blend`, Bolivia lending ID `IBD`. Bolivia’s display label is `IBRD`. | Japan’s administrative-region ID is empty. The three economy records have no FY2010 series, numerical Kenya GNI-per-capita measure, or first-assignment date for Bolivia. Snapshot dates are capture metadata. |
| NOAA | Key West January maximum `2.243`, Honolulu February minimum `1.134`, Key West February inferred flag `0`, Honolulu January MSL `1.478`. Height requests specify metres relative to each station’s local datum. | Key West February has no NAVD 88 series or conversion. Honolulu’s February HWI is empty. The monthly rows do not timestamp January’s Honolulu maximum. Both payloads include a March row but the published index selects January and February only. |

The four numbers and labels in each supported row agreed with the expected values. The twelve withheld cases have a reason a reviewer can check. The raw NOAA March value is a deliberate test of the boundary between retrieved bytes and the selected release. The evaluation key remains restricted to the scoring and independent review steps. A future builder can work from publisher schemas and the index alone. No retrieval method was run or scored in this review.

[Release and evaluator instructions](frozen/README.md)

