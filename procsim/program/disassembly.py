from procsim.isa.decoder import decode_instruction


def save_instructions(program, path):
    """Decode executable contents and write one instruction per line."""
    lines = []
    for start, end in program.text_ranges:
        for address in range(start, end - 3, 4):
            word = program.memory.read(address, 4)
            try:
                text = str(decode_instruction(word, address))
            except ValueError:
                text = '.word 0x%08x' % word
            lines.append('0x%08x: %08x  %s' % (address, word, text))
    with open(path, 'w') as output:
        output.write('\n'.join(lines) + '\n')
    return len(lines)
