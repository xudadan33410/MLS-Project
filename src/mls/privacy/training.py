from copy import deepcopy

from opacus import PrivacyEngine
from opacus.accountants import RDPAccountant

DELTA = 1e-5
NOISE = 1.2


def projected(account, batches, epochs):
    nxt = deepcopy(account)
    for _ in range(batches * epochs):
        nxt.step(noise_multiplier=NOISE, sample_rate=1/batches)
    return nxt.get_epsilon(delta=DELTA)


def privatize(net, opt, loader, account):
    engine = PrivacyEngine(accountant="rdp")
    engine.accountant = account
    net, opt, loader = engine.make_private(module=net, optimizer=opt, data_loader=loader,
                                           noise_multiplier=NOISE, max_grad_norm=1.0)
    return net, opt, loader
