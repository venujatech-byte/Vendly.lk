from app.services.listing_specs import listing_specs


def test_saved_spec_sources_conditions_and_corrections():
    product = {"description": "No ANC, ENC for calls. Playback up to 8 hours with ANC off.",
               "aiDescription": "Nano SIM slot. 20,000 mAh."}
    specs = listing_specs(product)
    assert specs["enc"]["supported"] is True
    assert specs["runtime"]["evidence"] == ["Playback up to 8 hours with ANC off."]
    assert specs["sim"]["source"] == "aiDescription"
    assert specs["capacity"]["evidence"] == ["20,000 mAh."]
    assert "calling" not in specs
    product.update(description="No ANC.", aiDescription="ANC supported.")
    assert listing_specs(product)["anc"]["supported"] is False
    assert "sim" not in listing_specs(product)
    product["description"] = "ANC supported. No ANC."
    assert listing_specs(product)["anc"]["supported"] is None
