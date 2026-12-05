from scripts.recount_asset_decisions import recount


def test_late_report_is_extra_and_cannot_rescue_missed_event():
    row = {'truth': [{'code': 3, 'onset': 30, 'source': 'BUS35'}]}
    call = {'code': 3, 'source': 'BUS35', 'detected': 74, 'publish_call_end_seconds': 2.501}
    stats, _ = recount([(row, {'alarms': [call]})])
    assert stats['counts']['detected'] == 0
    assert stats['counts']['extras'] == 1
    assert stats['counts']['quiet_extras'] == 0


def test_first_call_fixes_mixed_diagnosis_even_if_a_later_call_fixes_the_pmu():
    row = {'truth': [{'code': 6, 'onset': 30, 'source': 'BUS36', 'pmu': 'PMU2'}]}
    early = {'code': 6, 'source': 'BUS36', 'pmu': 'PMU6', 'detected': 51,
             'publish_call_end_seconds': 1.71}
    late = dict(early, pmu='PMU2', detected=57, publish_call_end_seconds=1.91)
    stats, _ = recount([(row, {'alarms': [early, late]})])
    assert stats['counts'] == dict(events=1, detected=1, family=1, joint=0, extras=1, quiet_extras=0)
