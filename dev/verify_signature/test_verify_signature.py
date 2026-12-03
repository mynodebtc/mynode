#!/usr/bin/python3
"""Tests for rootfs/standard/usr/bin/mynode_verify_signature.py.

    python3 test_verify_signature.py [--verifier PATH] [--quick] [--generate]

The stored signatures in vectors.json are always checked, so this runs on a device with nothing
but python3: copy this folder over and pass --verifier /usr/bin/mynode_verify_signature.py.

When the openssl on the PATH can sign with SLH-DSA (3.5 or later), fresh messages are also
signed with throwaway keys and the script has to agree with openssl on each of them.

  --verifier PATH   script to test (default: the one in this repo)
  --quick           alter a sample of each signature's chunks instead of every one
  --generate        rewrite vectors.json from new throwaway keys (needs that openssl)

Works on Python 3.7.
"""

import base64
import importlib.util
import json
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
VECTORS = os.path.join(HERE, "vectors.json")
REPO_VERIFIER = os.path.join(HERE, "..", "..", "rootfs", "standard", "usr", "bin",
                             "mynode_verify_signature.py")

OPENSSL_NAMES = {"slh-dsa-sha2-256s": "SLH-DSA-SHA2-256s"}
MANIFEST = b"version=0.3.99\ntype=raspi5\nsha256=" + b"0123456789abcdef" * 4 + b"\n"

results = {"passed": 0, "failed": 0, "skipped": 0}


def check(name, condition):
    if condition:
        results["passed"] += 1
    else:
        results["failed"] += 1
        print("FAIL: " + name)


def skip(name, reason):
    results["skipped"] += 1
    print("SKIPPED: {} ({})".format(name, reason))


def run(*command):
    return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def load_verifier(path):
    # Leave no __pycache__ beside the script, which may be the installed one in /usr/bin
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("mynode_verify_signature", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pem_to_raw(module, algorithm, pem, folder):
    key_path = os.path.join(folder, "key.pub")
    with open(key_path, "w") as key_file:
        key_file.write(pem)
    return module.read_public_key(key_path, algorithm)


def flip_bit(data, bit):
    changed = bytearray(data)
    changed[bit // 8] ^= 1 << (bit % 8)
    return bytes(changed)


def pseudo_random_bytes(seed, length):
    generator = random.Random(seed)
    return bytes(generator.getrandbits(8) for _ in range(length))


#
# Checks on one (key, message, signature) known to be valid
#

def check_valid_signature(module, label, algorithm, public, message, signature, quick):
    verify = module.ALGORITHMS[algorithm][2]
    check(label + ": valid signature accepted", verify(public, message, signature) is True)
    check(label + ": longer message rejected", verify(public, message + b"\x00", signature) is False)
    if message:
        check(label + ": changed message rejected",
              verify(public, flip_bit(message, 0), signature) is False)
        check(label + ": shorter message rejected", verify(public, message[:-1], signature) is False)
    check(label + ": truncated signature rejected", verify(public, message, signature[:-1]) is False)
    check(label + ": extended signature rejected",
          verify(public, message, signature + b"\x00") is False)
    check(label + ": empty signature rejected", verify(public, message, b"") is False)
    check(label + ": changed key rejected", verify(flip_bit(public, 7), message, signature) is False)
    check(label + ": truncated key rejected", verify(public[:-1], message, signature) is False)

    generator = random.Random(len(signature) + len(message))
    chunk = module.SLH_N
    chunks = list(range(len(signature) // chunk))
    if quick:
        chunks = sorted(set(chunks[::37] + chunks[:2] + chunks[-2:]))
    rejected = True
    for number in chunks:
        bit = number * chunk * 8 + generator.randrange(chunk * 8)
        if verify(public, message, flip_bit(signature, bit)) is not False:
            rejected = False
            print("  accepted with bit {} altered".format(bit))
    check(label + ": altered signature rejected in each of {} chunks".format(len(chunks)),
          rejected)


def relabel_key(module, algorithm, pem):
    """The same key bytes in a PEM that names a neighbouring algorithm."""
    prefix_bytes = len(module.ALGORITHMS[algorithm][0])
    der = bytearray(base64.b64decode("".join(pem.strip().splitlines()[1:-1])))
    der[prefix_bytes - 4] ^= 1
    return "-----BEGIN PUBLIC KEY-----\n{}\n-----END PUBLIC KEY-----\n".format(
        base64.b64encode(bytes(der)).decode())


def check_command_line(module, verifier, label, algorithm, pem, message, signature, folder):
    def write(name, content, mode="wb"):
        file_path = os.path.join(folder, name)
        with open(file_path, mode) as handle:
            handle.write(content)
        return file_path

    key = write("cli.pub", pem, "w")
    relabelled = write("cli.relabelled", relabel_key(module, algorithm, pem), "w")
    data = write("cli.data", message)
    sig = write("cli.sig", signature)
    changed = write("cli.changed", message + b"x")
    private = write("cli.private", "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n", "w")
    empty = write("cli.empty", b"")

    def call(*arguments):
        return run(sys.executable, verifier, *arguments)

    good = call(algorithm, key, sig, data)
    check(label + ": command exits 0 and prints Verified OK",
          good.returncode == 0 and good.stdout.strip() == b"Verified OK")
    cases = [
        ("changed file", (algorithm, key, sig, changed)),
        ("missing signature file", (algorithm, key, os.path.join(folder, "absent"), data)),
        ("missing data file", (algorithm, key, sig, os.path.join(folder, "absent"))),
        ("missing key file", (algorithm, os.path.join(folder, "absent"), sig, data)),
        ("empty signature file", (algorithm, key, empty, data)),
        ("empty key file", (algorithm, empty, sig, data)),
        ("private key file", (algorithm, private, sig, data)),
        ("key labelled as another algorithm", (algorithm, relabelled, sig, data)),
        ("ed25519 named", ("ed25519", key, sig, data)),
        ("unknown algorithm", ("rsa", key, sig, data)),
        ("argument missing", (algorithm, key, sig)),
        ("extra argument", (algorithm, key, sig, data, data)),
        ("no arguments", ()),
    ]
    for name, arguments in cases:
        result = call(*arguments)
        check("{}: command fails for {}".format(label, name),
              result.returncode != 0 and b"Verified OK" not in result.stdout)


#
# Stored vectors
#

def run_stored_vectors(module, verifier, quick, folder):
    with open(VECTORS) as vectors_file:
        stored = json.load(vectors_file)
    vectors = stored["vectors"]
    print("Stored vectors: {} (made with {})".format(len(vectors), stored["generated_with"]))
    seen = set()
    for number, vector in enumerate(vectors):
        algorithm = vector["algorithm"]
        label = "stored {} #{}".format(algorithm, number)
        public = pem_to_raw(module, algorithm, vector["public_key"], folder)
        message = base64.b64decode(vector["message"])
        signature = base64.b64decode(vector["signature"])
        check_valid_signature(module, label, algorithm, public, message, signature, quick)

        verify = module.ALGORITHMS[algorithm][2]
        for other in vectors:
            if other["algorithm"] == algorithm and other["public_key"] != vector["public_key"]:
                other_public = pem_to_raw(module, algorithm, other["public_key"], folder)
                check(label + ": another key rejected",
                      verify(other_public, message, signature) is False)
        if algorithm not in seen:
            seen.add(algorithm)
            check_command_line(module, verifier, label, algorithm, vector["public_key"], message,
                               signature, folder)
    check("stored vectors cover every algorithm", seen == set(OPENSSL_NAMES))


#
# Fresh signatures from openssl
#

class OpenSsl:
    def __init__(self, folder):
        self.folder = folder
        self.count = 0
        try:
            version = run("openssl", "version")
            self.version = version.stdout.decode().strip() if version.returncode == 0 else ""
        except OSError:
            self.version = ""

    def path(self, name):
        return os.path.join(self.folder, name)

    def new_key(self, algorithm):
        self.count += 1
        private = self.path("key{}.pem".format(self.count))
        public = self.path("key{}.pub".format(self.count))
        made = run("openssl", "genpkey", "-algorithm", OPENSSL_NAMES[algorithm], "-out", private)
        if made.returncode != 0:
            return None
        if run("openssl", "pkey", "-in", private, "-pubout", "-out", public).returncode != 0:
            return None
        with open(public) as public_file:
            return private, public, public_file.read()

    def sign(self, private, message, options=()):
        data = self.path("message")
        signature = self.path("signature")
        with open(data, "wb") as data_file:
            data_file.write(message)
        command = ["openssl", "pkeyutl", "-sign", "-inkey", private, "-rawin", "-in", data,
                   "-out", signature]
        for option in options:
            command += ["-pkeyopt", option]
        if run(*command).returncode != 0:
            return None
        with open(signature, "rb") as signature_file:
            return signature_file.read()

    def verifies(self, public, message, signature, options=()):
        data = self.path("message")
        sig = self.path("signature")
        with open(data, "wb") as data_file:
            data_file.write(message)
        with open(sig, "wb") as signature_file:
            signature_file.write(signature)
        command = ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", public, "-rawin",
                   "-in", data, "-sigfile", sig]
        for option in options:
            command += ["-pkeyopt", option]
        return run(*command).returncode == 0

    def usable(self):
        if not self.version:
            return False
        for algorithm in OPENSSL_NAMES:
            key = self.new_key(algorithm)
            if key is None or self.sign(key[0], b"probe") is None:
                return False
        return True


MESSAGE_LENGTHS = [0, 1, 2, 31, 32, 33, 46, 47, 48, 55, 56, 57, 63, 64, 65, 109, 110, 111, 112, 113,
                   119, 120, 127, 128, 129, 255, 256, 257, 1000, 4096, 65536]


def run_openssl_checks(module, openssl, quick, folder):
    print("Fresh signatures from " + openssl.version)
    for algorithm in sorted(OPENSSL_NAMES):
        verify = module.ALGORITHMS[algorithm][2]
        keys = [openssl.new_key(algorithm) for _ in range(2)]
        raws = [pem_to_raw(module, algorithm, key[2], folder) for key in keys]
        accepted = 0
        for number, length in enumerate(MESSAGE_LENGTHS):
            which = number % 2
            message = pseudo_random_bytes(length, length)
            signature = openssl.sign(keys[which][0], message)
            label = "{} {} byte message".format(algorithm, length)
            if signature is None:
                check(label + ": openssl signed it", False)
                continue
            if verify(raws[which], message, signature) is True:
                accepted += 1
            else:
                check(label + ": accepted", False)
            check(label + ": other key rejected",
                  verify(raws[1 - which], message, signature) is False)
            check(label + ": changed message rejected",
                  verify(raws[which], message + b"\x01", signature) is False)
        check("{}: all {} openssl signatures accepted".format(algorithm, len(MESSAGE_LENGTHS)),
              accepted == len(MESSAGE_LENGTHS))

        # One full set of alteration checks on a signature made just now
        signature = openssl.sign(keys[0][0], MANIFEST)
        check_valid_signature(module, "fresh " + algorithm, algorithm, raws[0], MANIFEST, signature,
                              quick)

        # openssl has to agree on a valid and an altered signature
        check(algorithm + ": openssl accepts the signature it made",
              openssl.verifies(keys[0][1], MANIFEST, signature))
        check(algorithm + ": openssl rejects an altered signature",
              not openssl.verifies(keys[0][1], MANIFEST, flip_bit(signature, 300)))

    # A signature bound to a context string is a different signature
    algorithm = "slh-dsa-sha2-256s"
    key = openssl.new_key(algorithm)
    raw = pem_to_raw(module, algorithm, key[2], folder)
    for option in ("context-string:mynode", "hexcontext-string:6d796e6f6465"):
        signature = openssl.sign(key[0], MANIFEST, [option])
        if signature is not None:
            break
    if signature is None:
        skip("signature with a context string", "this openssl would not make one")
    elif not openssl.verifies(key[1], MANIFEST, signature, [option]) or \
            openssl.verifies(key[1], MANIFEST, signature):
        skip("signature with a context string", "openssl ignored the option")
    else:
        check("slh-dsa-sha2-256s: signature with a context string rejected",
              module.slh_dsa_sha2_256s_verify(raw, MANIFEST, signature) is False)


def generate_vectors(openssl):
    plan = [
        ("slh-dsa-sha2-256s", [MANIFEST]),
        ("slh-dsa-sha2-256s", [b""]),
    ]
    vectors = []
    for algorithm, messages in plan:
        private, _, pem = openssl.new_key(algorithm)
        for message in messages:
            signature = openssl.sign(private, message)
            vectors.append({
                "algorithm": algorithm,
                "public_key": pem,
                "message": base64.b64encode(message).decode(),
                "signature": base64.b64encode(signature).decode(),
            })
        os.remove(private)
    with open(VECTORS, "w") as vectors_file:
        json.dump({"generated_with": openssl.version, "vectors": vectors}, vectors_file, indent=1)
        vectors_file.write("\n")
    print("Wrote {} vectors to {}".format(len(vectors), VECTORS))


def main(arguments):
    quick = "--quick" in arguments
    generate = "--generate" in arguments
    verifier = REPO_VERIFIER
    if "--verifier" in arguments:
        verifier = arguments[arguments.index("--verifier") + 1]
    verifier = os.path.abspath(verifier)
    print("Python {} testing {}".format(sys.version.split()[0], verifier))
    module = load_verifier(verifier)

    with tempfile.TemporaryDirectory() as folder:
        openssl = OpenSsl(folder)
        have_openssl = openssl.usable()
        if generate:
            if not have_openssl:
                print("--generate needs an openssl that signs with SLH-DSA")
                return 2
            generate_vectors(openssl)

        run_stored_vectors(module, verifier, quick, folder)
        if have_openssl:
            run_openssl_checks(module, openssl, quick, folder)
        else:
            skip("fresh openssl signatures",
                 "no openssl here that signs with SLH-DSA: " + (openssl.version or "none"))

    print("{passed} passed, {failed} failed, {skipped} skipped".format(**results))
    return 1 if results["failed"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
