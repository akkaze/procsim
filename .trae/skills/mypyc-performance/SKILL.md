---
name: mypyc-performance
description: procsim 项目自带的 mypyc 编译加速规范，覆盖构建流程、原生类注解要求、编译期陷阱、诊断技法与性能测量纪律。当在本项目中遇到 mypyc 构建失败、编译后段错误、性能对比、类型化改造、native 类化或加速优化时使用。不用于纯 Python 功能开发。
---

# mypyc 性能优化规范（procsim）

本文件是 procsim 项目自身的 mypyc 加速工程规范，随仓库提交（`.trae/skills/mypyc-performance/`），不是个人笔记。在项目中做任何 mypyc 相关改动都必须遵守；**每次新发现必须回写本文件**（见最后一节"维护"）。

## 一、构建与运行

| 操作 | 命令 |
|------|------|
| 编译安装 | `.venv/bin/python setup.py build_ext --inplace` 或 `make mypyc` |
| 回到纯 Python | `make clean-mypyc`（删除全部 `.so`） |
| 从零构建 | `rm -rf build && make clean-mypyc && .venv/bin/python setup.py build_ext --inplace` |
| 跑测试 | `/tmp/procsim_py -m pytest`，`PYTHONPATH=/tmp/pytest_pkgs` |

- `/tmp/procsim_py` 是 CPython 3.12.13；`.venv/bin/python` 用于构建（mypy 2.4.1）。
- `.so` 与 `.py` 同名同目录，导入时 `.so` 优先，所以源码改动在编译模式下不生效。
- **改了被编译类的字段注解/类级注解后必须 `rm -rf build` 从零构建**，增量构建的 ABI 不一致会在 import 时段错误。
- 构建耗时约 5 分钟，属正常。

## 二、加速原理（决定优先级）

- 只有**原生类（native class）+ 完整字段/局部变量注解**才有数量级收益。微基准（流水线式对象操作）：原生类+注解 0.0070s → 0.0006s（**11.7×**）；无注解类 0.0071s → 0.0117s（**0.61×，反而更慢**）。
- 收益来源：属性走固定内存偏移、局部变量用 C 类型、叶子函数被特化。
- 因此优先做：热点路径上的**数据结构原生类化 + 注解**，而不是给所有模块加编译。
- 改造顺序（已验证）：解码器/Cache 组织层 → Fetch → ROB/QueueEntry → LSQ/RS。

## 三、让类成为原生类的条件

1. 单一继承链，基类本身也是编译类。
2. 基类**不能是 `@trait`**：trait 无法被解释型类继承，`allow_interpreted_subclasses` 对 trait 无效，会连累整条链退化为非原生。
3. 需要被测试桩继承的基类：用普通类 + `@mypyc_attr(allow_interpreted_subclasses=True)`（本项目的 `Clocked` 即如此）。
4. 构造函数必须写成 `def __init__(self, ...) -> None`，**返回注解不能省**（见陷阱 1）。
5. 字段用类级注解声明（`width: int`），否则不走偏移访问。

## 四、陷阱清单

### 1. `selfleaks.py` 断言 `AssertionError: object`
- 现象：从零构建失败在 `mypyc/analysis/selfleaks.py:111 visit_call`，异常值 `object`。
- 原因：某个 `X.__init__` 的 `self` 参数被推导成 `builtins.object`，通常是因为该 `__init__` 没写 `-> None`（或 super 链上某基类根本没有 `__init__` 而落到 `object.__init__`）。
- 定位：用源码版 mypy 跑构建，并把断言改成 `assert isinstance(self_type, RInstance), (fn.class_name, self_type)`，即可打印触发的类名。
- 处置：给 `super().__init__()` 链上**每个**基类的 `__init__` 补 `-> None`；必要时给缺构造函数的基类补 `def __init__(self) -> None: pass`。

### 2. 编译后段错误（SIGSEGV）
- 原因：基类里"只有类级注解、没有赋值"的字段（如 `is_write: bool`）被当作**实例字段**；子类若用类属性覆盖（`Load.is_write = False`），该实例字段永不初始化，编译代码按偏移读未初始化内存。
- 处置：这类"用子类类属性表达"的概念不要声明成基类实例字段；容器元素类型标 `Any`。

### 3. `reversed(list[Any][:i])` 内部错误
- 现象：mypyc 内部 `AssertionError: Any`。
- 处置：改写为索引倒序 `for j in range(i - 1, -1, -1)`。

### 4. isinstance / issubclass 对编译类不可靠
- 现象：SoC 仿真后 `ABCMeta` 的 C 层子类缓存损坏，MRO 中确实存在的基类也返回 `False`（`__mro__`/`__bases__`/`__subclasses__` 正常）。
- 处置：热点路径用 `type(obj).__mro__` + dict 查找，或预计算类型标识；不要依赖 isinstance。

### 5. 模块级符号无法 patch
- 原因：编译模块的模块级符号是 C 静态全局，`patch.object(module, 'X', fake)` 无效。
- 处置：改成显式工厂/依赖注入，或把该模块排除编译。

### 6. 原生类没有 `__dict__`
- `self.__dict__ == other.__dict__` 之类比较会失败，改为显式逐字段比较。
- 类级常量从类上访问是 `getset_descriptor`，只能通过实例访问。

### 7. 注解参数改变异常语义
- mypyc 在原生函数入口对已注解参数做运行时类型检查，对外 API 写死 `word: int` 后，非法输入抛 `TypeError: int object expected` 而不是函数内部的 `ValueError`。
- 处置：需要自定义校验的入口参数保持 `Any`，进函数后 isinstance 收窄。

### 8. 解释型类继承编译类
- 被排除编译的模块若继承编译基类，会抛 "interpreted classes cannot inherit from compiled classes/traits"。
- 处置：整体编译，或把该依赖改为工厂注入后不继承。

### 9. 局部变量类型推断把 `Any` 值 unbox 成 `int`
- 现象：编译版运行时报 `TypeError: int object expected; got procsim.isa.vector.VectorValue`（或其它非 int 对象），纯 Python 全绿；Traceback 停在某个把 `Any` 结果赋给变量的源码行。
- 原因：**同一函数内同名局部变量的类型由第一次赋值决定**。若首次赋值来自刚加注解的属性（如 `RiscvInstruction.imm: int`），mypyc 把该变量推断为 C int，于是其它分支给同一变量赋 `Any`（寄存器值、ROB tag 字符串、VectorValue）时会插入 unbox 检查并抛错。
- 定位：README 式对齐源码行——生成的 C 在 `build/__native_*.c`，搜索 `CPy_AddTraceback("<file>.py", "<func>", <行号>, ...)`，紧邻的 `CPy_TypeError("int", ...)` 就是 unbox 点；函数符号形如 `CPyDef_<module>___<Class>___<method>`。
- 处置：在该变量**第一次赋值处**显式声明 `operand: Any = None`（只在后续分支声明会触发 mypy `no-redef`），使整个函数作用域保持 Any。
- 推论：给"可能承载立即数也可能承载 ROB tag/对象"的字段（imm、operand、value）加 `int` 注解前，先确认所有赋值点的类型。

### 10. `@dataclass` 类当热路径字典键
- 现象：`RequestId` 是 `@dataclass(frozen=True)`，一次 L1 命中往返里被哈希 5–6 次（`in`、两次插入、`get`、`pop`/`del`）。dataclass 生成的 `__hash__`/`__eq__`/`__init__` 都是解释型代码（`hash((a, b, c))` 每次重建元组再哈希三个字段），单次 `hash()` ≈ 0.12 µs，`RequestId('fetch', i)` 构造 ≈ 0.2 µs。
- 处置：改成普通原生类（`-> None` + 类级字段注解）并把哈希**在构造时算好存进 `_hash`**，`__hash__` 直接返回该 int；`__eq__` 用 `type(other) is RequestId` + `typing.cast` 再逐字段比较（mypyc 对 `object` 的 `type() is` 收窄要用 cast 才稳）。语义（可哈希、值相等、不可变）保持。
- 收益：L1 i-cache 命中往返（request+complete+read）约 1.96 µs，其中哈希与两次 `CacheLookup` 分配占比可观；`Fetch.operate` 组件耗时 -20%。

### 11. `Enum.value` 是描述符调用，不是属性读
- 现象：`Enum` 的 `value` 是 `enum.property`（DynamicClassAttribute 的替代实现），`op.value` 每次都进 `enum.py` 的解释型 `__get__`（≈0.2 µs）。解释型 profile 里 `enum.py:202(__get__)` 占 254k 次调用，来源是 `_classify`（`QUEUE_TYPE[op.value]`，每指令 3 次）、`instruction_delay`、`RiscvInstruction.__init__`、`fetch._decode_and_advance`。
- 处置：
  1. `RiscvInstruction` 构造时缓存 `self.op_value: int = op.value`，热路径（dispatch / commit / receive / fetch / decode）一律用 `op_value` 与 `*_VALUES` 集合、模块级 `_JAL = Opcode.JAL.value` 常量比较；
  2. `QueueEntry` 增加 `op_value: int`（默认 0，在 feed 时写入），提交与 `receive` 不再访问 `entry.op`；
  3. `_classify` 改成收 `op_value: int`，避免 `full()` 与 `feed()` 各算一次 `.value`。
- 注意：`is`/`==` 比较 Enum 成员本身也会走 `EnumMeta.__get__`（`Opcode.JALR` 就是一次类属性查找），所以能用 int 常量就不要在热路径写 `op == Opcode.X`。

### 12. 命中路径上不要为"取一个 word"分配查找对象
- `SetAssociativeCache.lookup()` 返回 `CacheLookup` 对象，`get()` 只是它的别名；`L1Cache._load_word/_store_word/_lookup` 每次都要这个对象。给 cache 加 `find(address) -> Optional[CacheLine]`、`word_at(word_address) -> Optional[int]`、`word_offset(address) -> int` 三个无分配方法后，原本每次读/写/查各一次的对象分配消失，`lookup()` 保留给外部 API 与测试。

### 13. debug 关闭时，热路径日志仍有调用与参数构造成本
- 项目的 `Logger.debug` 虽有 `_DEBUG_ENABLED` 门槛，但调用方仍会先构造 `**kwargs` 并执行一次方法调用；`L1Cache.self.log` 还是 `log.bind(cache=name)` 得到的 structlog bound logger，**绕过了 `Logger` 的快速门槛**。一次 i-cache 命中会调用 2 次 Fetch 日志和 3 次 L1 日志。
- 处置：在热路径调用点直接写 `if debug_enabled(): log.debug(...)`，让 kwargs 与事件都不构造；不要只依赖 logger 内部的过滤。开启 debug 后仍走原 logger，事件名、字段和顺序不变。
- 注意：验证日志时要在被测组件**构造之前**调用 `configure_logging(debug=True)`，因为 `bind()` 出来的 filtering logger 可能保留构造时的级别；否则会误判为日志被吞。
- 实测：i-cache 命中往返（request+complete+read）由合入 `issue_cycle` 后的 1.14 µs 降至 0.73 µs；`Fetch.operate` 总耗时约 0.134 s → 0.108 s。

### 14. 热路径上一次性的"身份对象"不值得分配
- 取指顺序请求原先用 `RequestId('fetch', seq)` 作 uid，只为在 `accesses` 字典里当键；它带 `source/index/kind` 三个字段和预存哈希，每条指令一次分配 + 一次 tuple 哈希（实测 `RequestId(...)` ≈ 0.20 µs，改掉 tuple 哈希后 0.07 µs）。
- 处置：**只在需要区分来源/种类的地方用 `RequestId`**（`prefetch`/`fill`/`writeback`），顺序取指直接用单调递增的 int 作为 uid——`uid: Any` 本就是"不透明身份"，`accesses` 与 `MSHR.waiters` 只做相等判断。注意测试替身里对 `request.uid.kind` 的检查要改成 `getattr(request.uid, 'kind', None)`。
- 推论：`L1Cache.request/complete` 的参数必须保持 `Any`（duck typed），**不能**收窄成 `CacheRequest`：L1D 直接被 LSQ 拿 `Load`/`Store` 指令对象调用。想省动态属性读取就在函数开头把 `uid/address/is_write` 各取一次存局部变量，再以基本类型传给 `CacheAccess.__init__`。
- 实测：i-cache 命中往返 0.73 µs → 0.49 µs（`RequestId` 0.07 + `CacheRequest` 0.08 + read 0.10 为下限）；`ipc_peak` 0.67s → 0.64s，纯 Python 1.10s → 1.03s。**语义验证手法**：`git worktree add /tmp/base_head HEAD`，让上一提交跑纯 Python 基准，`diff` 两边仿真报告（过滤沙箱警告）应逐字节相同。

### 15. 联合类型属性并不比 `Any` 慢；`str` 属性当字典键更快
- 曾经的经验（**已推翻**）：“把 `int | str` 这类联合字段写成注解，mypyc 会插入运行期检查，所以只会持平或更慢，因此这些字段应保持 `Any`。”
- 推翻依据（`mypyc` 直接编译对照微基准，20 万次同模式操作，取三轮中位）：
  | 写法 | 耗时 | 相对 `Any` |
  |------|------|-----------|
  | operand `Any` | 0.1256s | — |
  | operand `int \| str` | 0.1235s | 持平（-1.7%，噪声内） |
  | `tag: Any` 当字典键 | 0.1001s | — |
  | `tag: str` 当字典键 | 0.0895s | **-10.6%** |
- 结论与做法：
  1. 联合字段可以按语义标注，不会变慢；**但也没有收益**，所以本项目仍保留 `Any`（避免为了零收益去承担陷阱 9 的 unbox 风险）。
  2. **纯 `str` 字段值得标**：`IntegerLogical/Conditional/JumpRegister/Floating/VectorInteger/MemoryAccess/Binary` 的 `tag` 与 `Result.tag` 已标 `str`，因为 tag 在 ROB 里就是字典键（`future_queue[result.tag]`）。
  3. 前提是先审计赋值来源：本项目所有 `tag` 都是 `'ROB<n>'` 字符串（生产 `_tag()`、测试字面量），可安全收窄；`operation` 则**不能**标 `Opcode`——[test_reservation_station.py] 直接传 lambda。
- 复现方法：`.venv/bin/python -m mypyc /tmp/union_bench.py`，再用 `/tmp/procsim_py` 跑同名脚本（`.so` 优先），对比各变体耗时。

### 16. CI 与本地 mypyc 分组不同，可能出现“仅 CI 失败”的原生类属性错误
- 现象：`procsim/cli/live_plot.py` 本地编译模式 9 个测试全过，GitHub Actions 上 5 个构造 `LivePlot` 的测试全挂：`AttributeError: 'LivePlot' object has no attribute 'plt'`（`__init__` 里 `self.plt = plt` 一行）。
- 线索：本地全包是一个约 96 模块的单一 SCC，编成一个 `__native_*.c`；CI 日志却按模块单独 `building 'procsim.cli.live_plot' extension`（独立 `build/procsim/cli/live_plot.c`）。**分组策略随环境/依赖解析结果变化，原生类行为不能只在本地验证。**
- 处置：`cli/live_plot` 这类 I/O 密集、零编译收益的模块直接从 mypyc 排除（`--exclude procsim/cli/live_plot[.]py`），保持解释执行；该模块无人继承，排除不影响其它类。
- 教训：涉及原生类属性/继承的改动，本地全绿不代表 CI 全绿；合并前必须等 CI 的 mypyc 测试步骤跑完。

## 五、诊断技法

> **硬规则：不要修改 `.venv` 里的 mypyc 源码。** 需要插桩时只在 `/tmp` 的纯源码副本上改；万不得已临时改动了 `.venv`，调试完必须立刻还原：改回原语句、把移走的 `.so` 移回原位、删掉 `__pycache__` 里对应的 `.pyc`，然后确认 `import` 又回到 `.so`。

**编译版 mypy 会掩盖你对 mypyc 源码的改动**：`.venv` 里 mypy/mypyc 自身是 mypyc 编译的，改 `site-packages/mypyc/*.py` 不生效（同名 `.so` 优先，且还有 `__pycache__`），除非先移走 `.so`——这一步就是污染环境的开始，所以直接在副本上做。

可靠做法是复制一份纯源码 mypy 用于插桩诊断：

```bash
mkdir -p /tmp/procsim_mypy_pure_v2
tar -C .venv/lib/python3.12/site-packages --exclude='*.so' --exclude='__pycache__' \
    -cf - mypy mypyc | tar -C /tmp/procsim_mypy_pure_v2 -xf -
PYTHONPATH=/tmp/procsim_mypy_pure_v2 .venv/bin/python setup.py build_ext --inplace
```

在 `mypyc/analysis/attrdefined.py` 里打印 `cl.is_ext_class`、`inherits_python`、`allow_interpreted_subclasses`、`[(b.name, b.is_ext_class) for b in cl.mro]`，以及 `cl.get_method('__init__').sig`，就能直接看出某类为什么没成为原生类、`self` 为什么退化成 `object`。

注意：全包是一个约 96 模块的单一 SCC，无法通过缩小编译单元来二分定位，只能靠上述插桩。

### 编译版热点归因（py-spy 不适用时）
- py-spy 对 mypyc 出的 `.so` 无法展开原生帧：整段仿真会被归到调用它的 Python 模块（如 `<module> (procsim/__main__.py:3)` 占 80%+），只能看到少数解释型函数（`@dataclass` 生成代码、structlog 等）。
- 可用做法：在 Python 侧用**计时代理**替换 `clock._schedule[i].component` 之外的可替换协作者（`fetch.instruction_cache`、`lsq.memory`、`rob.register_file` 等字段是 `Any`，可直接换成代理对象），逐个方法累计 `perf_counter` 差值，得到"谁把时间花在谁身上"。注意 `ClockEntry.component` 有 `Clocked` 类型检查，不能替换组件本身，只能替换组件内部的协作者。
- 定位具体行：生成 C 中 `CPy_AddTraceback("<file>.py", "<func>", <行号>, ...)` 带源码行号，配合同位置的 `CPy_TypeError`/`CPy_TypeErrorTraceback` 可精确指出 unbox 失败点。

`/tmp/procsim_mypy_pure_v2` 是一次性副本，定位完即可删除；下次需要时用上面的 tar 命令几秒重建。**任何情况下不要把插桩过的 mypyc 副本留在 `.venv` 里。**

## 六、性能测量纪律

- 必须在**空闲机器**上交替跑（编译/纯 Python 交替），多轮取中位数；重负载下的结论不可信。
- 用 `ipc_peak` 等固定基准的中位数耗时做对比，不用单次结果。
- 改动一次只动一个维度（注解 / 原生类 / 数据结构），否则无法归因。

## 七、已知性能记录

| 阶段 | ipc_peak 中位数 |
|------|----------------|
| 未优化纯 Python | 1.64s |
| 热点改造后纯 Python | 1.30s |
| mypyc 默认 | 1.22s |
| + decoder/cache 注解 | 1.19s |
| + fetch | 1.15s |
| + ROB/QueueEntry | 1.08s |
| + LSQ/RS（MRO 缓存替代 isinstance） | 1.03s |
| 移除 trait + 核心类全原生（编译） | 1.01s |
| 同版本纯 Python | 1.25s |
| + 解码/缓存/前端注解 + 去 dataclass 化（编译） | 0.83s |
| + 每拍开销削减（Clock 快路径 / RS 轮询 / tracer） | 0.78s |
| + 请求标识/缓存查找/ROB tag/指令注解 | 0.72s |
| + opcode 值缓存（op_value）+ ClockEntry 原生类（编译） | 0.69s |
| 同版本纯 Python（解码优化同时受益） | 1.14s |
| + i-cache 往返记账合并与日志快路径（编译） | 0.67s |
| 同版本纯 Python | 1.10s |
| + 取指请求身份去对象化（int uid / 无元组哈希）（编译） | 0.64s |
| 同版本纯 Python | 1.03s |
| + `tag`/`Result.tag` 标 `str`（编译） | 0.63s |
| 同版本纯 Python | 1.06s |

注 1：早期"全 native 化收益为 0"的结论是"只 native 化、没配完整注解"的错误组合测得，已被微基准推翻，不要再引用。

注 2：真正移除 trait、让核心流水线类全部成为原生类后，编译版仅从 1.03s 降到 1.01s（约 2%），同版本纯 Python 仍是 1.25s，加速比约 1.24 倍。**结论：类是否原生不是当前瓶颈**，瓶颈在热点方法里大量 `Any` 字段导致的动态属性访问、每拍数百次小方法调用与 Enum/字符串哈希，继续提升要在热点字段精确注解与减少每拍调用次数上做。

注 3：第三轮的 1.01s → 0.83s（-18%）来自三件事，优先级从高到低：
1. **解码器每次调用新建 dict**：`_decode_word` 原来在函数体内为分支/访存/ALU/向量/FP 各建一次映射表，单条 0.92 µs；提到模块级常量后 0.27 µs（3.4×）。这类"每次调用重建常量表"在纯 Python 里常被忽略，但在热点里是最大单项。
2. **每次构造寄存器名**：`rd_prefix + str(rd)` 每条指令 2–4 次 `str()`+拼接，改为 32 项预生成名表 `_REGISTER_NAMES` + `_register_name()`。
3. **热数据结构去 `@dataclass` / 加类级注解**：`CacheLookup`/`CacheVictim`/`FetchedInstruction`/`PendingInstruction` 的 `@dataclass` 生成代码永远是解释型（py-spy 里显示为 `<string>:3 __create_fn__.__init__`），换成本地类 + `-> None` + 字段注解后，`L1Cache.operate` 从 1.19 µs 降到 0.52 µs。
另：`op in CONDITIONAL_BRANCHES`（Enum 集合）改为 `op.value in CONDITIONAL_BRANCH_VALUES`（int frozenset），全项目已有 `*_VALUES` 常量可复用。

注 4：0.83s → 0.78s 是"每拍固定开销"，编译版每拍只有 ~10 µs 余量，这类分配很显眼：
1. `Clock.tick` 原实现每拍建两个列表推导（`pending`/`due`）再求 `min`；组件全部与 CPU 同频时走 `_uniform` 快路径：不做边沿调度，直接按注册顺序 operate→trigger→累加 `next_fs`。注意 debug 绑定要用**推进前**的 `self.time_fs`，否则 `test_logging` 的 `time_fs` 断言会挂。
2. `ReservationStation.operate` 原来为每个候选能力建 `{u for u in units if not u.full()}` 集合；改成顺序找第一个非满单元，语义一致（同能力单元等价）。
3. `PerformanceTracer.operate` 每拍建 8 键 dict；改成局部变量 + 元组 `_last`。`BottleneckProfiler` 把 `processor.reorder_buffer/fetch` 等改成构造时缓存。
4. 组件内多次访问的 `Any` 协作者（如 `self.memory`）在热函数开头缓存成局部变量。

注 5：0.78s → 0.72s（-8%）与 0.72s → 0.69s（-4%）来自"每指令固定开销"，用解释型 cProfile（`/tmp` 无 `.so` 副本上跑 `-m cProfile -o`）定位比组件代理更省事：
1. **`RequestId` 从 frozen dataclass 换成原生类 + 预存哈希**（陷阱 10）：一次 i-cache 命中往返 1.96 µs 里 5–6 次哈希，`Fetch.operate` 组件耗时 -20%。
2. **缓存查找不再分配 `CacheLookup`**（陷阱 12）：`find/word_at/word_offset`。
3. **ROB tag 字符串复用**：`'ROB' + str(slot)` 原来每指令在 dispatch/commit/advance 里重复构造，改为模块级 `_TAGS` 列表按槽位缓存。
4. **`op.value` 描述符调用**（陷阱 11）：`RiscvInstruction.op_value` + `QueueEntry.op_value` + `*_VALUES`，每指令省 6–8 次 `enum.property.__get__`。
5. **注解补齐**：`Instruction.DELAY`、各指令类的 `tag/operation/operand*/size/signed/vl/imm`、`Result` 四个字段、`_PipelineEntry`（去掉 `__slots__` 改字段注解）、`ClockEntry` 去 `@dataclass`。
6. **LSQ 每拍重复劳动**：`entry.address` property 每拍每表项多次求值改成本地变量；`_overlaps_unknown` 先判空集；`completed_speculative_loads` 只在确实是投机 load 时才算地址集合。
经验：这一阶段单项都只有 0.1–0.3 µs，靠"每指令出现次数 × 次数"取胜；判断值不值得做，先数清每指令调用次数（`cProfile` 的 `ncalls/指令数`）。

注 6：0.69s → 0.67s 是 i-cache 请求/完成往返的两项削减：
1. `CacheAccess` 自带 `issue_cycle`，移除每次访问都要插入、完成时再弹出的 `issue_cycles` 字典；`average_latency_cpu_cycles` 改从 `accesses` 里统计 outstanding，口径不变。该项单独跑端到端仍在 0.69–0.70s 噪声内，不要单独宣称收益。
2. `L1Cache.request/complete/_lookup` 与 `Fetch._fill_requests/_fetch_next` 的日志在调用点用 `debug_enabled()` 挡住（陷阱 13），是本轮主要收益。合计使命中往返微基准 1.25 µs → 0.73 µs，端到端五轮中位数 0.69s → 0.67s；纯 Python 同时从 1.14s → 1.10s。
未做"命中即绕过 request 队列"：默认 `outstanding_requests=4` 且启用预取，直接跳过会改变后续 miss 的提前发射与 MSHR 并行度，不属于无语义变化的优化。

注 7：0.67s → 0.64s（-4.5%）是在 i-cache 往返上继续抠"每指令一次的对象与属性访问"（陷阱 14）：
1. 取指请求 uid 由 `RequestId('fetch', seq)` 改为单调 int，去掉每指令一次身份对象分配。
2. `RequestId.__init__` 的 `hash((source, index, kind))` 改为 `hash(source) ^ (index * 1000003) ^ hash(kind)`，省掉每个身份一个元组（该项对 fill/writeback/prefetch 同样受益）。
3. `CacheAccess.__init__` 改收 `uid/address/is_write` 基本类型，不再从 `Any` 请求对象做 3 次动态属性读取；`L1Cache.request` 开头把三个属性各取一次存局部变量。
4. `Fetch._fill_requests` 把 `instruction_cache`/`pending_fetches`/`outstanding_requests` 提成局部变量（`self.instruction_cache` 是 `Any`，每次动态 getattr）；`_fetch_next` 内联队首读取并用 `del lst[0]` 取代 `pop(0)` 的返回值。
语义验证：与上一提交的纯 Python 仿真报告逐字节比对一致（见陷阱 14 的 worktree 手法），说明周期、提交数、缓存统计都没变。

## 八、维护（时刻补充）

- 本文件是项目规范的一部分，修改应随代码一起提交，不要只留在本地。
- 每遇到新的 mypyc 行为、构建失败、段错误或收益数据，**先写进本文件对应小节**（陷阱 → 第四节，数据 → 第七节），再继续手头任务。
- 每个新结论同时往项目记忆 `Lessons Learned` 追加一条简短结论，并在条目末尾注明"详见 skill mypyc-performance"，不要把全文抄进记忆。
- 已知失效的经验要就地标注"已推翻"并写清推翻依据，不要直接删除，避免重复踩坑。
