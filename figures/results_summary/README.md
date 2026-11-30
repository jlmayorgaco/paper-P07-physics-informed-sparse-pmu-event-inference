# Seven-class results figure

Run pdfLaTeX on [summary.tex](summary.tex) from this directory. The manuscript includes the resulting vector artwork as [seven_class_results.pdf](../generated/seven_class_results.pdf). The CSV files and [data.tex](data.tex) contain the plotted values.

| Panels | Blind comparison and score |
| --- | --- |
| A–C | The [elapsed-time declarations](../../tables/generated/succ7_clock_declarations.csv) pair two frozen physics readers on 555 streams. Each cumulative step in B adds one timely exact diagnosis out of 510 events. Late correct declarations in C are part of the unmatched total. The [clock evidence](../../tables/generated/succ7_clock_evidence.json) gives the confusion counts, seven-class macro-F1 including unmatched alarms, and quiet-stream counts. |
| D–F | An earlier physics reader and the refitted ExtraTrees comparator processed the same 510 events in a separate cohort. The [declarations](../../tables/generated/recovery7_declarations.csv) identify both sites for mixed events. The [paired bootstrap intervals](../../tables/generated/recovery7_evidence.json) use 15 scenario blocks. The decision deadline is measured in PMU time. |
| G–I | The [PMU-time ledger](../../tables/generated/succ7_challenge_declarations.csv) and [elapsed-time ledger](../../tables/generated/succ7_challenge_clock_declarations.csv) score the same 24 later interventions and 24 recovery controls. Each point in I uses the observation horizon and onset-to-delivery time for one diagnosis in the [timing breakdown](../../tables/generated/succ7_later_timing.csv). |

Panel G shows the voltage angle at PMU 22 after its reports resumed. The two simulations share their full history through the report before the torque pulse at bus 38. Both angles are in degrees relative to that report. The recovery control provides a visual reference. The reader processed each stream independently. The trace comes from challenge records 19 (intervention) and 18 (control), indexed from zero. The [data seals](../../tables/generated/succ7_evidence.json) identify the original PMU tensor and simulation design under `challenge_seals.data`.
