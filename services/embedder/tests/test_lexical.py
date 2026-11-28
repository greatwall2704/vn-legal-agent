from app.models import lexical_weights

def test_bo_token_dac_biet_va_gop_max():
    # tokens 0, 1, 2, 3 are special/padding so they are dropped; token 5 appears twice, keep max = 0.3
    out = lexical_weights([0, 5, 7, 5, 2, 1], [0.9, 0.1, 0.0, 0.3, 0.8, 0.5], {0, 1, 2, 3})
    assert out == {5: 0.3}

def test_trong_so_am_bi_bo():
    out = lexical_weights([10, 11, 12], [-0.5, 0.4, -0.1], set())
    assert out == {11: 0.4}

def test_tra_ve_float():
    out = lexical_weights([9], [1], set())
    assert out == {9: 1.0}
    assert isinstance(out[9], float)
