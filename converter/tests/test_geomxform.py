import numpy as np

from flukageom.geomxform import matrix_to_gdml_tbxyz_deg, _rotation_from_z_to


def _tbxyz2matrix_deg(x, y, z):
    x, y, z = np.radians([x, y, z])
    cx, sx = np.cos(x), np.sin(x)
    cy, sy = np.cos(y), np.sin(y)
    cz, sz = np.cos(z), np.sin(z)
    mx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    my = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    mz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return mz @ my @ mx


def test_gdml_rotation_round_trip_is_the_transpose():
    # matrix_to_gdml_tbxyz_deg(R) must satisfy tbxyz2matrix(angles) == R.T
    # (GDML <rotation> is the passive/frame convention) -- verified
    # numerically against pyg4ometry.transformation in the derivation
    # session; this test pins that behaviour going forward.
    rng = np.random.default_rng(0)
    for _ in range(20):
        A = rng.normal(size=(3, 3))
        Q, _ = np.linalg.qr(A)
        if np.linalg.det(Q) < 0:
            Q[:, 0] *= -1
        x, y, z = matrix_to_gdml_tbxyz_deg(Q)
        reconstructed = _tbxyz2matrix_deg(x, y, z)
        np.testing.assert_allclose(reconstructed, Q.T, atol=1e-9)


def test_rotation_from_z_to_maps_local_z_onto_target():
    target = np.array([1.0, 2.0, -3.0])
    target = target / np.linalg.norm(target)
    r = _rotation_from_z_to(target)
    np.testing.assert_allclose(r @ np.array([0, 0, 1.0]), target, atol=1e-12)
