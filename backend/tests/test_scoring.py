import json

from app.reviews_service import score_form
from app.services import find
from tests.test_core import SEED


def test_seed_historical_score_is_7_7():
    tables = json.loads(SEED.read_text(encoding="utf-8"))["tables"]
    form = find(tables["review_forms"], "as-oct-m1-manager")
    result = score_form(tables, form, 10)
    assert str(result["score"]) == "7.70"
    assert str(result["coveredWeight"]) == "100"


def test_mixed_rating_scales_normalise_before_weighting():
    tables = json.loads(SEED.read_text(encoding="utf-8"))["tables"]
    find(tables["review_metrics"], "metric-delivery")["max_score"] = 5
    find(tables["review_responses"], "as-oct-m1-manager-delivery")["human_score"] = 4
    form = find(tables["review_forms"], "as-oct-m1-manager")
    assert str(score_form(tables, form, 10)["score"]) == "7.70"
