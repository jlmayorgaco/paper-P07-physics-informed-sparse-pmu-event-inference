"""Render the completed native CAL results without replacing primary evidence."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'reproducibility/native_seven_development/calibration_context06'
OUTPUT = ROOT/'docs/NATIVE_SEVEN_RESULTS_20261204.md'


def main():
    result = json.loads((SOURCE/'scores.json').read_text(encoding='utf-8'))
    receipt = json.loads((SOURCE/'receipt.json').read_text(encoding='utf-8'))
    m = result['point_metrics']
    labels = {1: 'Fault', 2: 'Line opening', 3: 'Shaft-input pulse', 4: 'PQ-load change',
              5: 'Missing PMU', 6: 'Physical event + missing PMU', 7: 'Magnitude corruption'}
    lines = ['# Native seven-class development results', '',
        'This is a complete CAL replay of the native state/input successor of MET_BAYES_GRAFO.',
        'It is not a new blind test, and it does not replace the primary article results.', '',
        f"The frozen run requested {receipt['records']} records with {receipt['events']} events.",
        'It used FIFO delivery at 30 Hz on four declared physical CPU lanes, a 1.5-s deadline,',
        'the TRAIN-fitted contextual process/observation parameters and decision cost C=1000.',
        'All predictions were sealed before scoring. Failed rows remain in the denominators.', '',
        '| Metric | Complete CAL result |', '|---|---:|',
        *[f'| {name} | {100*m[key]:.2f}% |' for name,key in
          [('Detection','detection'),('Family','family'),('Exact diagnosis','joint'),('Macro-F1','macro_f1')]],
        f"| Extra declarations | {int(m['extras'])} |", f"| Failed records | {result['failures']} |", '',
        '| Class | Events | Detected in time | Correct family | Exact diagnosis |', '|---|---:|---:|---:|---:|']
    for key, row in result['by_class'].items():
        lines.append(f"| {labels[int(key)]} | {row['events']} | {row['detected']} | {row['family']} | {row['joint']} |")
    lines += ['',
        '**The requested scientific target is unmet.** An earlier selected eight-case preflight',
        'delivered eight timely exact diagnoses and zero extras; that result did not generalize',
        'to the complete CAL cohort. Both attempts and the unsuccessful earlier preflights remain',
        'in the [audit register](../reproducibility/native_seven_development/preflight_audit.json).', '',
        '## Diagnosed mechanisms', '',
        '- Five load cases had correct source, family and onset proposals, all at onset +10 reports,',
        '  but were delivered after 51–61 reports rather than within 45. These are late declarations,',
        '  not absent load proposals.',
        '- Seven of the eight torque misses likewise have correct declarations delivered late.',
        '  The remaining case fails the native state propagation before that torque starts.',
        '- Rejected topology restoration and implausible compensating inputs concentrate many',
        '  extras. A source-only audit also found that the manual native stepping path omits the',
        '  producer’s connectivity check. Its impact on islanded buses and the local chart must',
        '  be checked before those errors are absorbed into model-noise calibration.',
        '- A proposed instantaneous-end helper initially assigned a positive Bayes factor to an',
        '  observationally identical hypothesis because it relinearized only one branch. That',
        '  diagnostic was refuted and never used for a reported reader score. The helper now',
        '  enforces identical likelihoods in that case and remains outside the evaluated reader.', '',
        '## Reproduction and scope', '',
        'The [source/parameter manifest](../reproducibility/native_seven_development/calibration_context06/manifest.json),',
        '[prediction ledger](../reproducibility/native_seven_development/calibration_context06/predictions.json),',
        '[scores](../reproducibility/native_seven_development/calibration_context06/scores.json) and',
        '[receipt](../reproducibility/native_seven_development/calibration_context06/receipt.json)',
        'preserve this attempt. The source archive SHA is', f"`{receipt['source_snapshot_zip_sha256']}`.",
        'The [reproduction guide](NATIVE_SEVEN_REPRODUCTION.md) gives the execution contract.', '',
        'No new independent test seed was issued. Expanded ExtraTrees and CNN-F controls have',
        'been fitted, but their new matched elapsed comparison is still pending. The article',
        'retains its older 510-event primary comparison; the two cohorts must not be pooled.', '']
    OUTPUT.write_text('\n'.join(lines), encoding='utf-8')
    print(OUTPUT)


if __name__ == '__main__':
    main()
