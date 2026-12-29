"""Homework 5 - Eve's case file.

Copy this file to  students/studentXX/hw5/solution.py  and fill in the functions.
Keep the function names and parameters exactly as they are: the unit tests call them.
"""
import hashlib
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in HERE.parents:                                   # makes  "import tools"  work from your folder
    if (folder / "assignments" / "hw5" / "tools.py").exists():
        sys.path.insert(0, str(folder / "assignments" / "hw5"))
        break
import tools  # noqa: E402  (english_score, break_vigenere, break_substitution, FREQUENCY, weak generators)

M = 1_000_000_000            # Alice's machine works with numbers of 9 digits
TYPES = ("transposition", "substitution", "vigenere", "lcg", "otp")
AZ = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# What you found in YOUR five messages. Fill it in as the investigation goes on.
FINDINGS = {
    "types": {
        "A": "vigenere",
        "B": "lcg",
        "C": "transposition",
        "D": "substitution",
        "E": "otp",
    },
    "multiply": 2381,        # Alice's machine: the number it multiplies by
    "add": 4253,             # Alice's machine: the number it adds
    "crib": "ANCIENTAQUEDUCT",
}


# ---------- ready - do not change ----------

def load_hw5(path=None) -> dict:
    """Read hw5.txt. Returns {"A": ..., "B": ...}: a str if the message is letters, bytes if it is hex."""
    path = Path(path) if path else HERE / "hw5.txt"
    messages, name = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1]
            messages[name] = ""
        elif name and line and not line.startswith("#"):
            messages[name] += line + (" " if " " in line else "")
    return {k: bytes.fromhex(v) if " " in v else v for k, v in messages.items()}


def next_number(x: int, multiply: int, add: int) -> int:
    """One step of Alice's machine."""
    return (multiply * x + add) % M


def previous_number(x: int, multiply: int, add: int) -> int:
    """One step backwards. (The mathematics is inside pow. Use it as a black box.)"""
    return (x - add) * pow(multiply, -1, M) % M


# ---------- step 1: diagnosis ----------

def _index_of_coincidence(text: str) -> float:
    """How 'spiky' the letter frequencies are.

    English is about 0.066. Random letters are about 0.038.
    """
    counts = Counter(text)
    n = len(text)
    return sum(count * (count - 1) for count in counts.values()) / (n * (n - 1))


def _chi_square_from_english(text: str) -> float:
    """Distance between the letter frequencies and normal English.

    Small means: E is common, T is common, Z is rare, and so on.
    """
    counts = Counter(text)
    n = len(text)
    total = 0.0
    for letter in AZ:
        observed = counts[letter] / n * 100
        expected = tools.FREQUENCY[letter]
        total += (observed - expected) ** 2 / expected
    return total


def diagnose(message) -> str:
    """Which cipher is it? message is a str of letters or bytes. Returns one of TYPES.
    Decide by numbers you compute, not by trying to break it."""
    if isinstance(message, (bytes, bytearray)):
        # Alice's numbers are below 1,000,000,000, so the first byte of
        # every 4-byte number is at most 59. XOR with a capital letter
        # (65..90) still gives a byte below 128.
        # In a true one-time pad, about half of those bytes are >= 128.
        first_bytes = message[0::4]
        big = sum(1 for byte in first_bytes if byte >= 128) / len(first_bytes)
        return "lcg" if big < 0.25 else "otp"

    # Letters: Vigenere spreads the frequencies out, so its IC is low.
    if _index_of_coincidence(message) < 0.055:
        return "vigenere"

    # Transposition and substitution both keep the English IC.
    # In transposition the letters themselves are unchanged, so the
    # frequencies match English letter by letter. In substitution the
    # shape is English but the letters are renamed, so they do not match.
    if _chi_square_from_english(message) < 30:
        return "transposition"
    return "substitution"


# ---------- step 3: the attack ----------

def _stream_from_block(block_index: int, block_value: int, length: int,
                       multiply: int, add: int) -> bytes:
    """Build the whole LCG stream from one known 4-byte block."""
    number_of_blocks = (length + 3) // 4
    blocks = [0] * number_of_blocks
    blocks[block_index] = block_value

    # Go forward from the known block.
    for i in range(block_index + 1, number_of_blocks):
        blocks[i] = next_number(blocks[i - 1], multiply, add)

    # Go backward from the known block.
    for i in range(block_index - 1, -1, -1):
        blocks[i] = previous_number(blocks[i + 1], multiply, add)

    stream = b"".join(block.to_bytes(4, "big") for block in blocks)
    return stream[:length]


def crack_lcg(ciphertext: bytes, crib: bytes, multiply: int, add: int):
    """The message was XORed with the stream of Alice's machine. The seed is secret.
    crib is somewhere in the message, nobody knows where. Return the whole message (bytes),
    or None if the crib is not in the message."""
    # Drag the crib along the ciphertext, one position at a time.
    for offset in range(len(ciphertext) - len(crib) + 1):
        # If the crib is really here, XOR gives us this piece of the stream.
        stream_piece = bytes(
            cipher_byte ^ crib_byte
            for cipher_byte, crib_byte in zip(ciphertext[offset:], crib)
        )

        # A machine number starts only at positions 0, 4, 8, ...
        # Find the first complete 4-byte block inside this piece.
        block_start = ((offset + 3) // 4) * 4
        if block_start + 4 > offset + len(crib):
            continue

        # Read that complete block as one number of the machine.
        piece_index = block_start - offset
        block_value = int.from_bytes(
            stream_piece[piece_index:piece_index + 4], "big"
        )

        # A real machine number has at most 9 digits.
        if block_value >= M:
            continue

        # Build the whole stream from this one block and check it
        # against the whole piece we got from the crib. This is how
        # we know the guess is right: the formula must fit everywhere,
        # not only in the one block we started from.
        stream = _stream_from_block(
            block_start // 4, block_value, len(ciphertext), multiply, add
        )
        if stream[offset:offset + len(crib)] != stream_piece:
            continue

        # The formula fits, so XOR the whole ciphertext with the stream.
        return bytes(
            cipher_byte ^ stream_byte
            for cipher_byte, stream_byte in zip(ciphertext, stream)
        )

    # No position made the formula fit: the crib is not in the message.
    return None


# ---------- step 4: the message nobody can read ----------

def two_keys(ciphertext: bytes):
    """Return two keys of 40 bytes. One turns the first 40 bytes of the ciphertext into a sensible message
    (40 capital letters, no spaces), and the other turns them into a message that says the opposite."""
    # Choose the two opposite messages first. Both are 40 capital letters.
    messages = [
        b"THEGATEISOPENANDTHEROADISCLEARANDSAFENOW",
        b"THEGATEISCLOSEDANDTHEROADISBLOCKEDANDNOW",
    ]

    # For a one-time pad, key = ciphertext XOR message.
    # So each chosen message gives a key that decrypts to that message.
    keys = []
    for message in messages:
        key = bytes(
            cipher_byte ^ message_byte
            for cipher_byte, message_byte in zip(ciphertext[:40], message)
        )
        keys.append(key)
    return keys


# ---------- step 5: your own generator ----------

def characterize(prg) -> dict:
    """Measure a generator. prg(seed: bytes, n: int) returns n bytes. The exact definitions are in the README.
    Returns {"ones": ..., "histogram": ..., "repeats": ..., "avalanche": ...}"""
    seed = bytes(range(16))
    stream = bytes(prg(seed, 65_536))

    # ones: what percent of all the bits are 1?
    ones = sum(bin(byte).count("1") for byte in stream)
    ones_percent = ones / (len(stream) * 8) * 100

    # histogram: how far the byte counts are from flat.
    # With 65,536 bytes, every value should appear about 256 times.
    counts = Counter(stream)
    histogram = sum((counts[value] - 256) ** 2 / 256 for value in range(256))

    # repeats: split into 8-byte blocks and count blocks seen before.
    seen_blocks = set()
    repeats = 0
    for i in range(0, len(stream), 8):
        block = stream[i:i + 8]
        if block in seen_blocks:
            repeats += 1
        seen_blocks.add(block)

    # avalanche: flip one bit of the seed at a time and compare
    # the first 64 bytes with the original first 64 bytes.
    original = bytes(prg(seed, 64))
    changed_bits = 0
    for bit in range(128):
        changed_seed = bytearray(seed)
        changed_seed[bit // 8] ^= 1 << (bit % 8)
        changed = bytes(prg(bytes(changed_seed), 64))
        changed_bits += sum(
            bin(a ^ b).count("1") for a, b in zip(original, changed)
        )
    avalanche = changed_bits / (128 * 64 * 8) * 100

    return {
        "ones": ones_percent,
        "histogram": histogram,
        "repeats": repeats,
        "avalanche": avalanche,
    }


def _starting_bytes(seed: bytes, count: int) -> list:
    """Fill the first bytes of the GFSR from a 16-byte seed.

    Only shifts and XOR are used. A seed of zeros is replaced by a
    fixed non-zero state, because an all-zero register stays zero.
    """
    state = int.from_bytes(seed[:16].ljust(16, b"\0"), "big")
    if state == 0:
        state = 0x9E3779B97F4A7C15F39CC0605CEDC834

    out = []
    while len(out) < count:
        # xorshift on a 128-bit state: shift, XOR, shift, XOR, shift, XOR.
        state ^= (state << 13) & ((1 << 128) - 1)
        state ^= state >> 7
        state ^= (state << 17) & ((1 << 128) - 1)
        out.extend(state.to_bytes(16, "big"))
    return out[:count]


def prg_v1(seed: bytes, n: int) -> bytes:
    """Version 1: a shift register, LFSR or GFSR. Only shifts and XOR (see the README)."""
    # GFSR with p = 250 and q = 103, one of the good choices in the README.
    # Every new byte is the XOR of the bytes 250 and 103 places back.
    words = _starting_bytes(seed, 250)
    while len(words) < n:
        words.append(words[-250] ^ words[-103])
    return bytes(words[:n])


def predict_v1(seen: bytes, n: int) -> bytes:
    """Break version 1. Eve saw these bytes of the stream. Return the next n bytes, without the seed."""
    # Eve knows the formula, so she does not need the seed.
    # The next byte is always seen[-250] XOR seen[-103], and then
    # the byte she just predicted becomes part of the list.
    words = list(seen)
    for _ in range(n):
        words.append(words[-250] ^ words[-103])
    return bytes(words[len(seen):])


def prg_v2(seed: bytes, n: int) -> bytes:
    """Version 2: a good generator. hashlib.sha256 is allowed as a black box."""
    # Hash the seed together with a counter: seed||0, seed||1, seed||2, ...
    # Every hash gives 32 new bytes. Eve sees the hashes, but she
    # cannot go backward from a hash to the seed or to the next block.
    out = bytearray()
    counter = 0
    while len(out) < n:
        block = hashlib.sha256(seed + counter.to_bytes(8, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:n])


if __name__ == "__main__":
    for letter, message in load_hw5().items():
        print(letter, "letters" if isinstance(message, str) else "bytes  ", len(message))
