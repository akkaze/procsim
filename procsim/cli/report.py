def print_report(soc, config, log):
    """Print final pipeline, register file, cache, memory, and bus statistics."""
    processor = soc.processor
    rob = processor.reorder_buffer
    clock = soc.clock
    register_file = processor.register_file
    vector_register_file = processor.vector_register_file
    l1i = processor.l1i
    l1d = processor.l1d
    memory = soc.memory
    axi = soc.axi
    main_memory = soc.main_memory
    cpu_config = config['cpu']

    print('ISA: %s' % processor.isa.isa_string)
    timing = processor.timing
    print('Pipeline: %d stage(s) x %d cycle(s) = %d cycles'
          % (timing.pipeline_depth, timing.stage_latency,
             timing.pipeline_latency))
    print('Pipeline Depth (IF/ID/ALU/Branch/LoadStore/Vector/FP/FP-div/FP-sqrt): '
          '%d/%d/%d/%d/%d/%d/%d/%d/%d'
          % (1, timing.pipeline_latency, timing.alu_latency,
             timing.branch_latency, timing.load_store_latency,
             timing.vector_latency, timing.fp_latency,
             timing.fp_div_latency, timing.fp_sqrt_latency))
    print('Instructions Issued: %d' % rob.n_issued)
    print('Instructions Committed: %d' % rob.n_committed)
    print('Cycles (CPU): %d' % clock.n_ticks)
    print('Instructions/Cycle (CPU): %.2f' % (rob.n_committed / clock.n_ticks))
    accuracy = max(1, rob.n_branch_correct) / max(
        1, (rob.n_branch_correct + rob.n_branch_incorrect))
    log.debug('simulation.end',
              cycles=clock.n_ticks,
              issued=rob.n_issued,
              committed=rob.n_committed,
              ipc=rob.n_committed / clock.n_ticks,
              branch_accuracy=accuracy)
    print('Branch Prediction Accuracy: %.2f' % accuracy)
    print('Speculative Memory Order Violations: %d'
          % rob.n_memory_order_violations)
    print('Execution Lanes (Integer/Branch/Vector/FP): %d/%d/%d/%d'
          % (len(processor.integer_units), len(processor.branch_units),
             len(processor.vector_units), len(processor.fp_units)))
    print('Register File Read Requests: %d' % register_file.n_read_requests)
    print('Register File Read Requests Accepted: %d' % register_file.n_read_accepted)
    print('Register File Read Requests Denied: %d' % register_file.n_read_denied)
    print('Register File Read Operands: %d' % register_file.n_read_operands)
    print('Register File Write Requests: %d' % register_file.n_write_requests)
    print('Register File Write Requests Accepted: %d' % register_file.n_write_accepted)
    print('Register File Write Requests Denied: %d' % register_file.n_write_denied)
    print('Register File Bank Conflicts: %d' % register_file.n_conflicts)
    print('Vector Register File Read Requests: %d'
          % vector_register_file.n_read_requests)
    print('Vector Register File Read Requests Accepted: %d'
          % vector_register_file.n_read_accepted)
    print('Vector Register File Read Requests Denied: %d'
          % vector_register_file.n_read_denied)
    print('Vector Register File Read Operands: %d'
          % vector_register_file.n_read_operands)
    print('Vector Register File Write Requests: %d'
          % vector_register_file.n_write_requests)
    print('Vector Register File Write Requests Accepted: %d'
          % vector_register_file.n_write_accepted)
    print('Vector Register File Write Requests Denied: %d'
          % vector_register_file.n_write_denied)
    print('Vector Register File Bank Conflicts: %d'
          % vector_register_file.n_conflicts)
    fp_register_file = processor.fp_register_file
    print('FP Register File Read Requests: %d'
          % fp_register_file.n_read_requests)
    print('FP Register File Read Requests Accepted: %d'
          % fp_register_file.n_read_accepted)
    print('FP Register File Read Requests Denied: %d'
          % fp_register_file.n_read_denied)
    print('FP Register File Read Operands: %d'
          % fp_register_file.n_read_operands)
    print('FP Register File Write Requests: %d'
          % fp_register_file.n_write_requests)
    print('FP Register File Write Requests Accepted: %d'
          % fp_register_file.n_write_accepted)
    print('FP Register File Write Requests Denied: %d'
          % fp_register_file.n_write_denied)
    print('FP Register File Bank Conflicts: %d'
          % fp_register_file.n_conflicts)
    print('CPU Frequency: %.2f MHz' % cpu_config['frequency_mhz'])
    axi_freq = cpu_config['frequency_mhz'] / config['axi']['clock_divider']
    print('AXI Frequency: %.2f MHz (CPU / %g)'
          % (axi_freq, config['axi']['clock_divider']))
    print('DRAM Frequency: %.2f MHz (from %s)'
          % (main_memory.frequency_mhz, config['dram']['timing_preset']))
    print('L1I Accesses: %d' % l1i.n_accesses)
    print('L1I Hits: %d' % l1i.n_hits)
    print('L1I Misses: %d' % l1i.n_misses)
    print('L1I Hit Rate: %.2f' % l1i.hit_rate)
    print('L1I MSHR Allocations/Merges: %d/%d'
          % (l1i.n_mshr_allocations, l1i.n_mshr_merges))
    print('L1I Max MSHR Occupancy: %d/%d'
          % (l1i.max_mshr_occupancy, l1i.mshr_capacity))
    print('L1D Accesses: %d' % l1d.n_accesses)
    print('L1D Hits: %d' % l1d.n_hits)
    print('L1D Misses: %d' % l1d.n_misses)
    print('L1D Hit Rate: %.2f' % l1d.hit_rate)
    print('L1D Writebacks: %d' % l1d.n_writebacks)
    print('L1D MSHR Allocations/Merges: %d/%d'
          % (l1d.n_mshr_allocations, l1d.n_mshr_merges))
    print('L1D Max MSHR Occupancy: %d/%d'
          % (l1d.max_mshr_occupancy, l1d.mshr_capacity))
    print('L1D MSHR Allocation Stalls: %d' % l1d.n_mshr_blocked)
    print('L1D Average Latency (CPU cycles): %.2f' % l1d.average_latency_cpu_cycles)
    print('Memory Reads: %d' % memory.n_reads)
    print('Memory Writes: %d' % memory.n_writes)
    print('Average Memory Latency (CPU cycles): %.2f'
          % memory.average_latency_cpu_cycles)
    print('AXI Read Requests: %d' % axi.n_read_requests)
    print('AXI Read Bursts: %d' % axi.n_read_bursts)
    print('AXI Read WRAP Bursts: %d' % axi.n_wrap_bursts)
    print('AXI Read Beats: %d' % axi.n_read_beats)
    print('DRAM Read Transactions: %d' % main_memory.n_read_transactions)
    if main_memory.n_read_transactions:
        print('AXI Read Beats per DRAM Read: %.2f'
              % (axi.n_read_beats / main_memory.n_read_transactions))
        print('DRAM Reads per AXI Read Burst: %.2f'
              % (main_memory.n_read_transactions / axi.n_read_bursts))
        print('DRAM Read Transactions Saved by Burst: %d'
              % max(0, axi.n_read_beats - main_memory.n_read_transactions))
    else:
        print('AXI Read Beats per DRAM Read: 0.00')
        print('DRAM Reads per AXI Read Burst: 0.00')
        print('DRAM Read Transactions Saved by Burst: 0')
    print('AXI Write Requests: %d' % axi.n_write_requests)
    print('AXI Write Bursts: %d' % axi.n_write_bursts)
    print('AXI Write Beats: %d' % axi.n_write_beats)
    print('DRAM Write Transactions: %d' % main_memory.n_write_transactions)
    print('AXI Bursts: %d' % axi.n_bursts)
    print('AXI Burst Beats: %d' % axi.n_burst_beats)
    print('AXI Average Burst Length: %.2f' % axi.average_burst_length)
    print_bottleneck_analysis(soc)


def print_bottleneck_analysis(soc):
    """Print the per-cycle stall histogram collected by the profiler."""
    profiler = getattr(soc, 'bottleneck', None)
    if profiler is None or not profiler.enabled or not profiler.total:
        return
    rob = soc.processor.reorder_buffer
    fetch = soc.processor.fetch
    load_store_queue = soc.processor.load_store_queue
    print('Bottleneck Analysis (cycles sampled: %d):' % profiler.total)
    for label, cycles, fraction in profiler.summary():
        print('  %-52s %6d (%5.1f%%)' % (label, cycles, 100 * fraction))
    print('  Fetched/Committed Instructions: %d/%d (%.2fx speculative work)'
          % (fetch.n_instructions_fetched, rob.n_committed,
             fetch.n_instructions_fetched / max(1, rob.n_committed)))
    print('  Branch Mispredict Flushes: %d' % rob.n_flushes)
    print('  Memory-Order Replays: %d' % rob.n_memory_order_violations)
    print('  Store-to-Load Forwarded Loads: %d'
          % load_store_queue.n_forwarded_loads)
