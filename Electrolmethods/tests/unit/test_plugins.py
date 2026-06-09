"""
tests/unit/test_plugins.py
───────────────────────────
Unit tests for all four tallying plugins.
Each plugin is tested against known-answer test cases (correctness validation).
Invalid ballot detection is also verified per the interface contract.
"""

import pytest
from app.plugins.plurality_plugin import Plugin as Plurality
from app.plugins.borda_plugin    import Plugin as Borda
from app.plugins.stv_plugin      import Plugin as STV
from app.plugins.liquid_plugin   import Plugin as Liquid


# ─── Plurality ────────────────────────────────────────────────────────────────

class TestPlurality:
    def setup_method(self):
        self.p = Plurality()

    def test_method_name(self):
        assert self.p.method_name == "plurality"

    def test_simple_election(self):
        ballots = [
            {"choice": "Alice"}, {"choice": "Alice"}, {"choice": "Alice"},
            {"choice": "Bob"},   {"choice": "Bob"},
            {"choice": "Carol"},
        ]
        result = self.p.count_votes(ballots)
        assert result["winner"] == "Alice"
        assert result["tally"]["Alice"] == 3
        assert result["valid_ballots"] == 6

    def test_tie_returns_one_winner(self):
        ballots = [{"choice": "Alice"}, {"choice": "Bob"}]
        result = self.p.count_votes(ballots)
        assert result["winner"] in ("Alice", "Bob")

    def test_invalid_ballot_missing_choice(self):
        valid, errors = self.p.validate_ballot({})
        assert not valid
        assert len(errors) > 0

    def test_invalid_ballot_empty_choice(self):
        valid, errors = self.p.validate_ballot({"choice": "  "})
        assert not valid

    def test_empty_election(self):
        result = self.p.count_votes([])
        assert result["winner"] is None

    def test_describe_results(self):
        result = self.p.count_votes([{"choice": "Alice"}, {"choice": "Bob"}, {"choice": "Alice"}])
        description = self.p.describe_results(result)
        assert "Alice" in description
        assert "WINNER" in description


# ─── Borda ────────────────────────────────────────────────────────────────────

class TestBorda:
    def setup_method(self):
        self.b = Borda()

    def test_method_name(self):
        assert self.b.method_name == "borda"

    def test_simple_borda(self):
        # 3 candidates, 3 voters
        # Voter 1: Alice=1, Bob=2, Carol=3  → Alice: 2pts, Bob: 1pt, Carol: 0pts
        # Voter 2: Alice=1, Bob=2, Carol=3  → same
        # Voter 3: Bob=1, Alice=2, Carol=3  → Bob: 2pts, Alice: 1pt, Carol: 0pts
        ballots = [
            {"rankings": {"Alice": 1, "Bob": 2, "Carol": 3}},
            {"rankings": {"Alice": 1, "Bob": 2, "Carol": 3}},
            {"rankings": {"Bob": 1, "Alice": 2, "Carol": 3}},
        ]
        result = self.b.count_votes(ballots)
        # Alice total: 2+2+1=5, Bob: 1+1+2=4, Carol: 0+0+0=0
        assert result["winner"] == "Alice"
        assert result["tally"]["Alice"] == 5
        assert result["tally"]["Bob"] == 4

    def test_invalid_ballot_duplicate_ranks(self):
        valid, errors = self.b.validate_ballot({"rankings": {"Alice": 1, "Bob": 1}})
        assert not valid
        assert any("unique" in e.lower() for e in errors)

    def test_invalid_ballot_zero_rank(self):
        valid, errors = self.b.validate_ballot({"rankings": {"Alice": 0}})
        assert not valid


# ─── STV ─────────────────────────────────────────────────────────────────────

class TestSTV:
    def setup_method(self):
        self.s = STV()

    def test_method_name(self):
        assert self.s.method_name == "stv"

    def test_simple_single_seat(self):
        # Alice: 4 first-prefs, Bob: 2, Carol: 1 → Alice elected immediately
        ballots = [
            {"rankings": {"Alice": 1, "Bob": 2, "Carol": 3}},
            {"rankings": {"Alice": 1, "Bob": 2, "Carol": 3}},
            {"rankings": {"Alice": 1, "Carol": 2, "Bob": 3}},
            {"rankings": {"Alice": 1, "Carol": 2, "Bob": 3}},
            {"rankings": {"Bob":   1, "Alice": 2, "Carol": 3}},
            {"rankings": {"Bob":   1, "Carol": 2, "Alice": 3}},
            {"rankings": {"Carol": 1, "Bob": 2, "Alice": 3}},
        ]
        result = self.s.count_votes(ballots, seats=1)
        assert result["winner"] == "Alice"

    def test_validate_ballot_valid(self):
        valid, errors = self.s.validate_ballot({"rankings": {"Alice": 1, "Bob": 2}})
        assert valid
        assert errors == []

    def test_validate_ballot_duplicate_ranks(self):
        valid, errors = self.s.validate_ballot({"rankings": {"Alice": 1, "Bob": 1}})
        assert not valid

    def test_describe_results(self):
        result = self.s.count_votes([{"rankings": {"Alice": 1, "Bob": 2}}])
        desc = self.s.describe_results(result)
        assert "STV" in desc


# ─── Liquid Democracy ─────────────────────────────────────────────────────────

class TestLiquid:
    def setup_method(self):
        self.l = Liquid()

    def test_method_name(self):
        assert self.l.method_name == "liquid"

    def test_direct_votes_only(self):
        ballots = [
            {"vote_type": "direct", "choice": "Alice", "voter_id": "v1"},
            {"vote_type": "direct", "choice": "Alice", "voter_id": "v2"},
            {"vote_type": "direct", "choice": "Bob",   "voter_id": "v3"},
        ]
        result = self.l.count_votes(ballots)
        assert result["winner"] == "Alice"

    def test_delegation_resolved(self):
        # v2 delegates to v1 who votes for Alice
        ballots = [
            {"vote_type": "direct",   "choice": "Alice", "voter_id": "v1"},
            {"vote_type": "delegate", "delegate_to": "v1", "voter_id": "v2"},
        ]
        result = self.l.count_votes(ballots)
        assert result["tally"].get("Alice", 0) == 2  # both votes for Alice

    def test_cycle_detection(self):
        # v1 → v2 → v1 (cycle)
        ballots = [
            {"vote_type": "delegate", "delegate_to": "v2", "voter_id": "v1"},
            {"vote_type": "delegate", "delegate_to": "v1", "voter_id": "v2"},
        ]
        result = self.l.count_votes(ballots)
        assert len(result["unresolvable"]) == 2

    def test_concentration_warning(self):
        # One delegate gets all votes
        ballots = [
            {"vote_type": "direct",   "choice": "Alice", "voter_id": "v1"},
            {"vote_type": "delegate", "delegate_to": "v1", "voter_id": "v2"},
            {"vote_type": "delegate", "delegate_to": "v1", "voter_id": "v3"},
            {"vote_type": "delegate", "delegate_to": "v1", "voter_id": "v4"},
            {"vote_type": "delegate", "delegate_to": "v1", "voter_id": "v5"},
        ]
        result = self.l.count_votes(ballots)
        assert len(result["concentration_warnings"]) > 0

    def test_invalid_ballot_missing_voter_id(self):
        valid, errors = self.l.validate_ballot({"vote_type": "direct", "choice": "Alice"})
        assert not valid


# ─── Plugin substitution overhead ─────────────────────────────────────────────

class TestPluginSubstitution:
    def test_all_plugins_implement_interface(self):
        from app.core.plugin_interface import TallyingPlugin
        for P in [Plurality, Borda, STV, Liquid]:
            assert isinstance(P(), TallyingPlugin)

    def test_substitution_latency(self):
        import time
        from app.core.plugin_loader import load_plugin
        methods = ["plurality", "borda", "stv", "liquid"]
        for method in methods:
            start = time.perf_counter()
            load_plugin(method)
            elapsed_ms = (time.perf_counter() - start) * 1000
            assert elapsed_ms < 500, f"Plugin substitution for {method} took {elapsed_ms:.1f}ms > 500ms"
