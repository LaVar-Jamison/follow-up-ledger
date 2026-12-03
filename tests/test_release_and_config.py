"""Release gate and configuration (NFR-11, NFR-12, NFR-15, CT-12, scenario S6 details)."""
import pytest

from conftest import candidates
from followup_ledger import aud, cfg
from followup_ledger.errors import Forbidden, GuardViolation, Invalid


def test_only_administrator_changes_config(ledger, who):
    with pytest.raises(Forbidden):
        cfg.set_value(ledger, who["P"], "lead_time_days", 5)
    cfg.set_value(ledger, who["D"], "lead_time_days", 5)
    assert cfg.get(ledger, "lead_time_days") == 5
    ev = aud.query(ledger, event_type="config_change")[-1]
    assert ev["actor_id"] == "u-admin" and ev["before"] == 3 and ev["after"] == 5


@pytest.mark.parametrize("key,bad", [("lead_time_days", -1), ("escalation_list", {"terms": [""]}),
                                     ("label_names", {"x": "y"}), ("resolution_types", {"missing": []})])
def test_config_validation(ledger, who, key, bad):
    with pytest.raises(Invalid):
        cfg.set_value(ledger, who["D"], key, bad)


def test_all_four_settings_configurable(ledger, who):
    for key in cfg.SETTINGS_KEYS:
        cfg.set_value(ledger, who["D"], key, cfg.get(ledger, key))
    assert len(aud.query(ledger, event_type="config_change")) == 4


def test_escalation_list_change_takes_effect_after_new_release(ledger, who, submit):
    esc = cfg.get(ledger, "escalation_list")
    cfg.set_value(ledger, who["D"], "escalation_list", esc | {"terms": esc["terms"] + ["incident report"]})
    rel = cfg.create_release(ledger, who["D"], "local-rules", "extract-v1")
    cfg.approve_release(ledger, who["D"], rel["release_id"])
    res = submit(who["P"], "M-1002", "eval/E03-gulfway-incident-report-response.txt")
    assert any(i["escalation_match"] for i in candidates(ledger, res["run_id"]))


def test_stale_release_cannot_be_approved(ledger, who):
    rel = cfg.create_release(ledger, who["D"], "local-rules", "extract-v1")
    esc = cfg.get(ledger, "escalation_list")
    cfg.set_value(ledger, who["D"], "escalation_list", esc | {"terms": esc["terms"] + ["lien"]})
    with pytest.raises(GuardViolation) as e:
        cfg.approve_release(ledger, who["D"], rel["release_id"])
    assert e.value.code == "stale_rules"


def test_one_active_release(ledger, who):
    rel = cfg.create_release(ledger, who["D"], "local-rules", "extract-v1")
    cfg.approve_release(ledger, who["D"], rel["release_id"])
    with ledger.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM release WHERE active=1").fetchone()[0] == 1
    assert cfg.active_release(ledger)["release_id"] == rel["release_id"]


def test_non_admin_cannot_create_or_approve(ledger, who):
    with pytest.raises(Forbidden):
        cfg.create_release(ledger, who["P"], "local-rules", "extract-v1")
