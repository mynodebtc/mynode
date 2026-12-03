#!/usr/bin/python3
"""Verify a detached signature over a file.

Usage: mynode_verify_signature.py <algorithm> <public key> <signature> <file>

  algorithm    slh-dsa-sha2-256s
  public key   PEM public key of that algorithm
  signature    raw signature, as written by "openssl pkeyutl -sign -rawin"
  file         the signed file (read into memory, so meant for small files)

Prints "Verified OK" and exits 0 when the signature is valid. Anything else exits non-zero,
including a file that cannot be read or a key of another algorithm.

slh-dsa-sha2-256s follows FIPS 205 with an empty context string.
Only the Python standard library is used, and the code runs on Python 3.7.
"""

import base64
import hashlib
import sys

#
# SLH-DSA-SHA2-256s (FIPS 205). Parameter names follow table 2 of the standard.
#

SLH_N = 32      # bytes per hash value
SLH_H = 64      # total tree height
SLH_D = 8       # layers of trees
SLH_HP = 8      # height of each tree (h')
SLH_A = 14      # height of each FORS tree
SLH_K = 22      # FORS trees
SLH_LGW = 4     # bits per WOTS+ digit
SLH_M = 47      # message digest bytes

SLH_W = 1 << SLH_LGW
SLH_LEN1 = 8 * SLH_N // SLH_LGW
SLH_LEN2 = 3
SLH_LEN = SLH_LEN1 + SLH_LEN2

SLH_FORS_BYTES = SLH_K * (SLH_A + 1) * SLH_N
SLH_XMSS_BYTES = (SLH_HP + SLH_LEN) * SLH_N
SLH_SIG_BYTES = SLH_N + SLH_FORS_BYTES + SLH_D * SLH_XMSS_BYTES

# Address types
SLH_WOTS_HASH = 0
SLH_WOTS_PK = 1
SLH_TREE = 2
SLH_FORS_TREE = 3
SLH_FORS_ROOTS = 4


def _slh_address(layer, tree, kind, keypair, word2, word3):
    # Compressed address: layer (1 byte), tree (8), type (1), then the three type-specific words
    return (bytes([layer]) + tree.to_bytes(8, "big") + bytes([kind]) +
            keypair.to_bytes(4, "big") + word2.to_bytes(4, "big") + word3.to_bytes(4, "big"))


def _slh_base_2b(data, bits, count):
    digits = []
    position = 0
    held = 0
    total = 0
    for _ in range(count):
        while held < bits:
            total = (total << 8) | data[position]
            position += 1
            held += 8
        held -= bits
        digits.append((total >> held) & ((1 << bits) - 1))
        total &= (1 << held) - 1
    return digits


class _SlhHashes:
    """The tweakable hashes F, H and T for one public key seed."""

    def __init__(self, pk_seed):
        self._sha256 = hashlib.sha256(pk_seed + bytes(64 - SLH_N))
        self._sha512 = hashlib.sha512(pk_seed + bytes(128 - SLH_N))

    def f(self, address, value):
        state = self._sha256.copy()
        state.update(address + value)
        return state.digest()[:SLH_N]

    def h(self, address, value):
        state = self._sha512.copy()
        state.update(address + value)
        return state.digest()[:SLH_N]


def _slh_mgf1_sha512(seed, length):
    output = b""
    counter = 0
    while len(output) < length:
        output += hashlib.sha512(seed + counter.to_bytes(4, "big")).digest()
        counter += 1
    return output[:length]


def _slh_wots_public_key(hashes, signature, message, layer, tree, keypair):
    digits = _slh_base_2b(message, SLH_LGW, SLH_LEN1)
    checksum = sum(SLH_W - 1 - digit for digit in digits)
    checksum <<= (8 - (SLH_LEN2 * SLH_LGW) % 8) % 8
    checksum_bytes = checksum.to_bytes((SLH_LEN2 * SLH_LGW + 7) // 8, "big")
    digits += _slh_base_2b(checksum_bytes, SLH_LGW, SLH_LEN2)

    ends = []
    for chain in range(SLH_LEN):
        node = signature[chain * SLH_N:(chain + 1) * SLH_N]
        for step in range(digits[chain], SLH_W - 1):
            node = hashes.f(_slh_address(layer, tree, SLH_WOTS_HASH, keypair, chain, step), node)
        ends.append(node)
    return hashes.h(_slh_address(layer, tree, SLH_WOTS_PK, keypair, 0, 0), b"".join(ends))


def _slh_xmss_root(hashes, leaf, signature, message, layer, tree):
    wots_signature = signature[:SLH_LEN * SLH_N]
    auth_path = signature[SLH_LEN * SLH_N:]
    node = _slh_wots_public_key(hashes, wots_signature, message, layer, tree, leaf)
    for height in range(SLH_HP):
        sibling = auth_path[height * SLH_N:(height + 1) * SLH_N]
        address = _slh_address(layer, tree, SLH_TREE, 0, height + 1, leaf >> (height + 1))
        if (leaf >> height) & 1 == 0:
            node = hashes.h(address, node + sibling)
        else:
            node = hashes.h(address, sibling + node)
    return node


def _slh_fors_public_key(hashes, signature, digest, tree, keypair):
    indices = _slh_base_2b(digest, SLH_A, SLH_K)
    roots = []
    for number in range(SLH_K):
        offset = number * (SLH_A + 1) * SLH_N
        index = (number << SLH_A) + indices[number]
        node = hashes.f(_slh_address(0, tree, SLH_FORS_TREE, keypair, 0, index),
                        signature[offset:offset + SLH_N])
        for height in range(SLH_A):
            start = offset + (height + 1) * SLH_N
            sibling = signature[start:start + SLH_N]
            address = _slh_address(0, tree, SLH_FORS_TREE, keypair, height + 1, index >> (height + 1))
            if (index >> height) & 1 == 0:
                node = hashes.h(address, node + sibling)
            else:
                node = hashes.h(address, sibling + node)
        roots.append(node)
    return hashes.h(_slh_address(0, tree, SLH_FORS_ROOTS, keypair, 0, 0), b"".join(roots))


def slh_dsa_sha2_256s_verify(public, message, signature):
    """True when signature is a valid SLH-DSA-SHA2-256s signature of message (empty context)."""
    if len(public) != 2 * SLH_N or len(signature) != SLH_SIG_BYTES:
        return False
    pk_seed = public[:SLH_N]
    pk_root = public[SLH_N:]
    randomizer = signature[:SLH_N]
    fors_signature = signature[SLH_N:SLH_N + SLH_FORS_BYTES]
    tree_signatures = signature[SLH_N + SLH_FORS_BYTES:]

    # Pure signing prefixes the message with a zero byte and the context length (zero here)
    prefixed = b"\x00\x00" + message
    inner = hashlib.sha512(randomizer + pk_seed + pk_root + prefixed).digest()
    digest = _slh_mgf1_sha512(randomizer + pk_seed + inner, SLH_M)

    fors_digest_bytes = (SLH_K * SLH_A + 7) // 8
    tree_bits = SLH_H - SLH_HP
    tree_bytes = (tree_bits + 7) // 8
    leaf_bytes = (SLH_HP + 7) // 8
    fors_digest = digest[:fors_digest_bytes]
    tree = int.from_bytes(digest[fors_digest_bytes:fors_digest_bytes + tree_bytes], "big")
    tree &= (1 << tree_bits) - 1
    leaf = int.from_bytes(digest[fors_digest_bytes + tree_bytes:
                                 fors_digest_bytes + tree_bytes + leaf_bytes], "big")
    leaf &= (1 << SLH_HP) - 1

    hashes = _SlhHashes(pk_seed)
    node = _slh_fors_public_key(hashes, fors_signature, fors_digest, tree, leaf)
    for layer in range(SLH_D):
        xmss_signature = tree_signatures[layer * SLH_XMSS_BYTES:(layer + 1) * SLH_XMSS_BYTES]
        node = _slh_xmss_root(hashes, leaf, xmss_signature, node, layer, tree)
        leaf = tree & ((1 << SLH_HP) - 1)
        tree >>= SLH_HP
    return node == pk_root


#
# Command line
#

# algorithm: (DER encoding that precedes the raw key in a PEM public key, raw key bytes, verifier)
ALGORITHMS = {
    "slh-dsa-sha2-256s": (bytes.fromhex("3050300b0609608648016503040318034100"), 64,
                          slh_dsa_sha2_256s_verify),
}

PEM_BEGIN = "-----BEGIN PUBLIC KEY-----"
PEM_END = "-----END PUBLIC KEY-----"


def read_public_key(path, algorithm):
    """Raw public key bytes from a PEM file, which must hold a key of the named algorithm."""
    der_prefix, key_bytes, _ = ALGORITHMS[algorithm]
    with open(path, "r", encoding="ascii") as key_file:
        lines = [line.strip() for line in key_file.read().strip().splitlines()]
    if len(lines) < 3 or lines[0] != PEM_BEGIN or lines[-1] != PEM_END:
        raise ValueError("not a PEM public key")
    der = base64.b64decode("".join(lines[1:-1]), validate=True)
    if len(der) != len(der_prefix) + key_bytes or not der.startswith(der_prefix):
        raise ValueError("not a {} public key".format(algorithm))
    return der[len(der_prefix):]


def verify_file(algorithm, key_path, signature_path, data_path):
    """True only when the signature file is a valid signature of the data file."""
    verifier = ALGORITHMS[algorithm][2]
    public = read_public_key(key_path, algorithm)
    with open(signature_path, "rb") as signature_file:
        signature = signature_file.read()
    with open(data_path, "rb") as data_file:
        data = data_file.read()
    return verifier(public, data, signature) is True


def main(arguments):
    if len(arguments) != 4 or arguments[0] not in ALGORITHMS:
        sys.stderr.write("Usage: mynode_verify_signature.py <{}> <public key> <signature> <file>\n"
                         .format("|".join(sorted(ALGORITHMS))))
        return 2
    try:
        valid = verify_file(*arguments)
    except Exception as error:
        sys.stderr.write("Error: {}\n".format(error))
        valid = False
    if valid is True:
        print("Verified OK")
        return 0
    print("Verification failure")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
