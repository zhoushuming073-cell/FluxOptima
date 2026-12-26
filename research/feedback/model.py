"""Synthetic observations and the one-input VRS forecast frontier."""
import numpy as np

C = np.array([16., 32., 48., 64., 80.])
DIMS = (3, 5, 8, 12, 16)
SCENES = ("steady", "shift", "reversal", "noise")
H = .5
TOP = 25.6
PAGES = 3000.
OBS = 200
STEPS = 7000  # even continuous switching at minimum service finishes by 6819


def episode(seed, scene, steps):
    """Only extra proxy measurements differ between the last three domains."""
    if scene not in SCENES:
        raise ValueError(scene)
    generators = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(4)]
    g, env, labels, sensor = generators
    long = 96 if scene == "steady" else 24
    block = (np.arange(steps) + g.integers(long)) // long
    states = env.uniform(-1, 1, (block[-1] + 1, 4))[block]
    if scene == "steady":
        states = .85*states[:1] + .15*states
    delay, pressure, disk, nuisance = states.T
    rtt = 2.1 + 1.25*delay
    knee = 47 - 24*pressure
    writer = 24 - 10*disk
    jitter = np.exp(.04*labels.normal(size=steps))
    latency = rtt[:, None] + .004*np.maximum(0., C-knee[:, None])**2
    rates = np.clip(jitter[:, None] * np.minimum(writer[:, None], C/latency), 1., TOP)

    # Dimensionless proxies. These are not hardware measurements.
    eps = sensor.normal(size=(steps, 16))
    x = np.column_stack((delay, disk, pressure, pressure, delay, disk, pressure,
                         nuisance, delay, pressure, disk, pressure, delay, disk,
                         nuisance, pressure))
    scales = [.23, .30, .65, .13, .13, .18, .20, .50, .23, .22, .25, .3, .27, .26, .8, .3]
    if scene == "reversal":
        x[:, [3, 6, 9, 11, 15]] *= -1
    if scene == "noise":
        eps[:, 3:] *= 6
    return x + eps*np.array(scales), rates


def fit():
    """One randomized logged action and one observed outcome per training time."""
    samples = []
    for seed in range(16):
        for scene in SCENES[:2]:
            x, y = episode(seed, scene, 600)
            action = np.random.default_rng(5000+seed*2+SCENES.index(scene)).integers(len(C), size=len(x))
            samples.append((x, action, y[np.arange(len(x)), action]))
    x, a, y = map(np.concatenate, zip(*samples))
    mean, sd = x.mean(0), x.std(0)
    z = (x-mean)/sd
    # Fixed 96 training peers; retain rows, order and scaling across dimensions.
    peers = z[np.random.default_rng(773).choice(len(z), 96, replace=False)]
    coefs = []
    for d in DIMS:
        coeff = []
        for j in range(len(C)):
            mask = a == j
            u = np.column_stack((np.ones(mask.sum()), z[mask, :d]))
            reg = np.diag([0]+[10]*d)
            coeff.append(np.linalg.solve(u.T@u + reg, u.T@y[mask]))
        coefs.append(np.array(coeff).T)
    return mean, sd, peers, coefs


def predict(x, fitted):
    mean, sd, _, coef = fitted
    z = (x-mean)/sd
    return np.clip(np.stack([b[0] + z[..., :d] @ b[1:] for d, b in zip(DIMS, coef)], -2), 1, TOP)


def frontier(p):
    """Exact upper envelope at the five budgets. Supports batched leading axes."""
    out = np.maximum.accumulate(p, axis=-1)
    for k in range(1, len(C)-1):
        for i in range(k):
            for j in range(k+1, len(C)):
                w = (C[k]-C[i])/(C[j]-C[i])
                out[..., k] = np.maximum(out[..., k], (1-w)*p[..., i]+w*p[..., j])
    return out


def choose(p, f, dea):
    near = p >= .97*p.max(axis=-1, keepdims=True)
    return np.argmax(near & ((f-p <= 1e-8) | ~np.asarray(dea)[..., None]), axis=-1)
