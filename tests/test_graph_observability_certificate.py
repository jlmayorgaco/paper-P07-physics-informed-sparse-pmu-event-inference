import unittest

from models.graph_observability_certificate import (
    Line, audit_native_controllers, certify_fault_unobservable,
    native_monitored_current_line_ids,
)


class GraphCertificateTests(unittest.TestCase):
    def setUp(self):
        # IEEE-39-style small cut: LINE20-34 is open (ue=0), leaving bus 34
        # with only the local generator branch. No PMU is at 34.
        self.lines = [
            Line("LINE20-34", 20, 34, 0),
            Line("LINE34-35", 34, 35, 1),
            Line("LINE35-36", 35, 36, 1),
            Line("LINE2-3", 2, 3, 1),
        ]
        self.common = dict(bus=34, bus_ids=[2,3,20,34,35,36], lines=self.lines,
                           voltage_pmu_buses=[2,3,20], monitored_current_lines=["LINE2-3"],
                           controller_audit_complete=True)

    def test_open_cut_is_neutral_certificate(self):
        got = certify_fault_unobservable(**self.common)
        self.assertTrue(got.certified)
        self.assertEqual(got.component, (34,35,36))
        self.assertEqual(got.bayes_factor, 1.0)
        self.assertEqual(got.log_bayes_factor, 0.0)

    def test_reclosing_cut_invalidates_certificate(self):
        closed = [Line(x.idx, x.bus1, x.bus2, 1 if x.idx == "LINE20-34" else x.ue)
                  for x in self.lines]
        got = certify_fault_unobservable(**{**self.common, "lines": closed})
        self.assertFalse(got.certified)
        self.assertIsNone(got.bayes_factor)
        self.assertIn(20, got.component)

    def test_active_monitored_current_in_component_invalidates(self):
        got = certify_fault_unobservable(**{**self.common,
            "monitored_current_lines": ["LINE34-35"]})
        self.assertFalse(got.certified)
        self.assertIn("observed active branch current", got.reason)

    def test_controller_link_connects_remote_observation(self):
        got = certify_fault_unobservable(**{**self.common,
            "controller_dependencies": [(34, 2)]})
        self.assertFalse(got.certified)
        self.assertIn(2, got.component)

    def test_incomplete_or_global_controller_audit_fails_closed(self):
        for kw in ({"controller_audit_complete": False}, {"global_controller_path": True}):
            got = certify_fault_unobservable(**{**self.common, **kw})
            self.assertFalse(got.certified)
            self.assertIsNone(got.log_bayes_factor)

    def test_only_effective_ue_topology_counts(self):
        # An open line may appear commanded closed in u; this helper only takes
        # the effective ue status and must not bridge on a false desired status.
        got = certify_fault_unobservable(**self.common)
        self.assertTrue(got.certified)

    def test_native_terminal_mask_requires_current_coordinates(self):
        class V:
            def __init__(self, values): self.v = values
        class LineTable:
            idx = V(["LINE2-3", "LINE20-34"])
        class System: Line = LineTable()
        class Plant:
            system = System()
            _terminal_lines = [0, 1]
        import numpy as np
        mask = np.zeros((2,5), bool)
        mask[1,0] = True  # voltage-only on the isolated bus
        self.assertEqual(native_monitored_current_line_ids(Plant(), mask), ())
        mask[0,3] = True
        self.assertEqual(native_monitored_current_line_ids(Plant(), mask), ("LINE2-3",))

    def test_native_controller_audit_resolves_remote_stabilizer_and_fails_closed(self):
        class Param:
            def __init__(self, v): self.v = v
        class Model:
            group = "PSS"
            n = 1
            bus = Param(["34.0"])
            busr = Param(["2"])
            busr2 = None
            busf = Param(["F2"])
            busf2 = None
        class BusFreq:
            idx = Param(["F2"])
            bus = Param(["34.0"])
        class Sys:
            models = {"IEEEST": Model()}
        Sys.BusFreq = BusFreq()
        audited = audit_native_controllers(Sys(), external_paths_reviewed=True)
        self.assertTrue(audited["complete"])
        self.assertEqual(audited["dependencies"], ((2, 34),))
        self.assertFalse(audit_native_controllers(Sys())["complete"])

    def test_native_controller_audit_rejects_unresolved_or_unknown_remote_paths(self):
        class Param:
            def __init__(self, v): self.v = v
        class Model:
            group = "PSS"
            n = 1
            bus = Param(["34"])
            busr = Param(["88"])
            busr2 = None
            busf = None
            busf2 = None
        class Sys:
            models = {"CUSTOM_PSS": Model()}
        got = audit_native_controllers(Sys(), external_paths_reviewed=True)
        self.assertFalse(got["complete"])
        self.assertTrue(got["global_or_unknown"])

    def test_native_controller_audit_skips_registered_empty_models(self):
        class Param:
            def __init__(self, v): self.v = v
        class EmptyUnknown:
            group = "PSS"
            n = 0
            bus = Param([])
            busr = Param([])
        class Sys:
            models = {"UNSUPPORTED_EMPTY_PSS": EmptyUnknown()}
        got = audit_native_controllers(Sys(), external_paths_reviewed=True)
        self.assertTrue(got["complete"])
        self.assertEqual(got["dependencies"], ())

    def test_syn_gen_mapping_skips_empty_member_then_uses_active_member(self):
        from collections import OrderedDict
        class Param:
            def __init__(self, v): self.v = v
        class EmptySynGen:
            group = "SynGen"
            n = 0
            idx = Param([])
            bus = Param([])
        class ActiveSynGen:
            group = "SynGen"
            n = 1
            idx = Param(["GENROU_1"])
            bus = Param([30])
        class ActiveGov:
            group = "TurbineGov"
            n = 1
            syn = Param(["GENROU_1"])
            busr = busr2 = busf = busf2 = None
        class Sys:
            models = OrderedDict((
                ("GENCLS", EmptySynGen()),
                ("GENROU", ActiveSynGen()),
                ("TGOV1N", ActiveGov()),
            ))
        got = audit_native_controllers(Sys(), external_paths_reviewed=True)
        self.assertTrue(got["complete"], got["reasons"])


if __name__ == "__main__":
    unittest.main()
