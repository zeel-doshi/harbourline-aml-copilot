"""Password verification for the fixed local synthetic accounts."""

import hashlib
import hmac

# Username, actor ID, unique salt and derived hash. Demo passwords are documented in README.
ACCOUNTS = {
    "l1.north": ("l1",
        "7e2f9a3950f9ae06e14b02a798337e17", "c5492b5aa95c0b1e0faa394dd0059bb38f75d738031c64cacee886db53c9af07"),
    "l1.south": ("l1-south",
        "9f0e13985bfc9a38a214b69f1fc6b0d0", "6aa833e8ace0e67a508cd6e193f8339f8c44b43159ef52d16e67ee32b8817d7b"),
    "l2": ("l2",
        "c5982197a23fc81518bffa28202865e4", "a78d863ab7749b87423080f1c4b07dede05dffed67e8b9f19df169edbb85e080"),
    "l2.south": ("l2-south",
        "3a791e002e6a640a723df7b48c06d95d", "556460676281b21d8b80e29d10f3e0168ceed57c1b195e82abdcb34f04a87091"),
    "qa": ("qa",
        "1c0b45959af3c88da6ce9edc8f83a243", "3757ad2e770f5112577b574406828f5ee8f6a5094b9cde0102e2429fa72b1807"),
    "owner": ("owner",
        "8bc845a7af62354c2353eee8d2dbf901", "b08bb13565270587dc7d53052deade6783060f7ce6e85936e26316ee1b5082eb"),
    "compliance": ("cco",
        "fabe3d4d0866d53915c475da7a895a61", "7af4c0360ee66dec4af2b96b65aa7995f3b3b5f3cfeb8f58d365eba6b99f41a4"),
    "partner": ("partner",
        "7b7236dda645434bac8b03a1cbe26554", "d5e220a6c970a94be068b7ddc821b2b1e8a2cb8c350ffb2b81bc09578e39bd27"),
    "model.risk": ("risk",
        "8caeca41b5b80589d7d6e7504a9c7638", "873f1edc61a4d1a8ed046712935a84518b5409fdecbcb77ab945158100d88a02"),
    "infosec": ("security",
        "6e380dcf449d7bd6cc5b75644c2d0d39", "d85cb0de2495158e2898732872333d651b63dd47dae97eb96833b4c4c6e52ea3"),
    "dpo": ("privacy",
        "f8160050a1a8b67a13d610f954d03041", "4edbd91c029b3755e4c5e412f61347a3027c47a7995202026e985b8ab9a703ae"),
}
UNKNOWN_ACCOUNT = (None, "3e58cbe2954fdf7e0e934f7bab3d24d7", "2a0a9aaa081f8f43ca7c1b65289c45cfc6b72dc99ab5ee0edc80fd2a473b8072")


def authenticate(username, password):
    actor, salt, expected = ACCOUNTS.get(username.strip().lower(), UNKNOWN_ACCOUNT)
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1, dklen=32)
    if hmac.compare_digest(actual, bytes.fromhex(expected)):
        return actor
    return None
