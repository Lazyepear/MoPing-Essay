# 段首句契约：末句逻辑类型与词汇三重筛（opening-check v1.0）

> 本文件是全库**唯一真值源**。`SunSanwu-continuation-grading`／`continuouswriting01`／`continuouswriting-design`／
> `continuouswriting-alignment`／`continuouswriting-textanalysis-output` 及课件类技能，凡涉及
> "写续文"或"评续文"，一律以本文件为准，不再各自改写。
>
> 立文缘由（2026-11-17）：cherry 篇范文第一段写"祖父医嘱 + Rakesh 当夜浇水"，
> 第二段给定段首句为 *Thanks to Rakesh and Grandfather's efforts, tiny new leaves finally emerged.*
> 三个功能词全部欠债，且"当晚浇水→次日发芽"违反常识。同日批改侧又出现
> "原句与改正一字不差"的捏造条目。两者同源，见 §6。

## 1 段首句是合同，不是句子

给定段首句里每一个**功能词**都是债主，上一段必须逐项偿还。

| 债主 | 触发标记 | 上一段应付什么 |
|---|---|---|
| 并列 | and / both / as well as / with | 两个主语**各有独立动作**，不能一个说话一个干活 |
| 所有格 | X's efforts / X's words / their | X 本人有对应行为；**台词不算劳动**，诊断不算照料 |
| 复数与程度 | efforts / attempts / days / hard | 反复、多日、费力，不是一次性动作 |
| 时间副词 | finally / at last / ever since / years later | 前段末必须落到"漫长无变化、久到放弃期待" |
| 因果标记 | thanks to / because of / as a result | 前段是因，本句是果；因果两侧都要有实体动作 |

**清单法**：动笔前把段首句抄在纸上，圈出上表五类标记，逐条写"由哪句偿还"。
圈不出对应句的，先补该句，再动笔写正文。

## 2 末句与段首句只允许两种逻辑关系

| 关系 | 例 | 判定 |
|---|---|---|
| 过程—结果 | 他每天去找 → 芽终于长出来 | 合格 |
| 未完成—完成 | 他还在浇水，但不再找绿芽 → 芽终于长出来 | 合格，`finally` 独立完成衔接 |
| **否定—反转** | 他开始怀疑祖父说错了 → 芽终于长出来 | **禁止** |

**为什么禁止**：反转必须由 however / but / yet 标记。给定段首句是命题人的，**不会为你的末句提供标记位置**，
你也没有权限往里插词。凡"必须插 however 才读得通"的末句，都是死句。

**唯一例外**：段首句本身含 However / But / Yet / Still，此时反转合法，但上一段必须显式写出否定预期，
让转折词有东西可转。

**替换动作**：把"断定不会发生"降级为"找而未得"。
"他开始怀疑祖父说错了" → "他还在浇水，但不再找绿芽了"。
低点保住了，人设也保住了（后者没有让主角背叛原文那句承诺）。

## 3 时间跨度也是债

`finally` 之前的等待必须有刻度，至少一句时间推进（*Weeks passed.* / *All that spring,* / *Time and again,*）。

- 禁止"当晚浇水 → 次日发芽"式跳变：植物、伤口、技艺、关系，都不存在一夜反转。
- 变化越慢，前段越要给"毫无动静"的段落，结果句才有重量。
- 时间刻度最好落在**第一段末句**，因为它是与段首句直接相邻的那一句。

## 4 命题侧对称自查（出题人）

段首句是命题人写的，所以命题人要先替学生算一遍：

1. 段首句预设了反转吗？预设了就自带转折词，别让学生去补他无权补的词。
2. 段首句的功能词（and / efforts / finally）在原文里找得到依据吗？
   原文只交代一个人照料，段首句却写两人 efforts，等于要求所有考生凭空补一个人。
3. 段首句的时间副词与原文时间线相容吗？原文刚过一夜，段首句写 *years later* 就是断层。

## 5 词汇三重筛（连带规则）

判超纲**不许只看"是否在高中 3098 表内"**。3098 是高中段词表，不含义务教育词汇，
拿"表内布尔值"当难度判断，会把初中词全判死。

| 筛层 | 判据 | 例 |
|---|---|---|
| 1 | 高中 3098 表内 | trunk、net、soil、seed、whisper |
| 2 | 表外但属义务教育／中考范围 | sting、bud、handful、knelt、bare、bundle、curl |
| 3 | 两层都不是 | **stake、taut、trot** |

**局部修补铁律**：换掉一个超纲词，新词必须重过同一把筛子。
2026-11-17 事故：为替 `stake` 写成 `held the net taut`，替换词比原词更偏。

**换写法优先于换词**：`taut` 这类"精确但超纲"的形容词，正确解法是改场景，不是找同义词。
不写"把网绷紧"，写"网离树干一个手掌宽，山羊够不着"——用可数的具体动作替掉不可数的形容词。

## 6 同源错误：预期代偿

把"这个文类／这个位置**应该**存在的文本"当成"**已经**存在的文本"引用。

| 场景 | 引用了什么 | 缺了什么 |
|---|---|---|
| 写作 | "两人一起救树"的情节预期 → 直接落笔 `Grandfather's efforts` | 前一段没有祖父的劳动 |
| 批改 | "Last but not least 常被写成 …not the least" 的先验 → 造出条目 | 原句里根本没有那个错 |

共同点：**两个错误都只在"并置"时才显形**。
- 把原句与改正并排，才看出二者一字不差；
- 把段首句与上段末句并排逐词回指，才看出祖父没干活。

顺读（读着通不通）抓不住并置错误。自检必须做成"并排比对"这个动作，而不是"再读一遍"。

## 7 交付前五问（答不上就返工）

1. 段首句的 and／'s／复数／时间词／因果词，各有对应句吗？逐条指出来。
2. 末句与段首句是"过程—结果"或"未完成—完成"吗？两句之间需要 however 吗？需要就换末句。
3. 从末句到"结果"的时间跨度够吗？有没有时间刻度句？
4. 本次新换的词，过三重筛了吗？
5. 段首句要求的每个人称，在前一段有没有**动作**（不是台词、不是诊断）？

## 8 案例：cherry 篇三稿

| 稿次 | 第一段末句 | 问题 |
|---|---|---|
| 一 | That evening Rakesh drove four stakes…, and carried water until his arms ached. | `and`、`'s`、`efforts`、`finally` 四项全欠；`stake` 超纲；当晚→次日跳变 |
| 二 | …Weeks passed. Nothing happened. Rakesh began to think his grandfather had been wrong. | 时间刻度补上了，但末句是**否定预期**，与段首句构成反转，无 however 可插 |
| 三 | …Rakesh watered it every evening; Grandfather felt the soil each morning. Weeks passed. Nothing green appeared. He kept watering it, but stopped looking for green. | 五类债主全清；末句为"未完成"；`stopped looking` 反过来解释了第二段的 `almost missed them` |

第三稿连带解决了两个隐患：
人物关系不拧（主角没有背叛原文的承诺）；"差点错过"有了因果（不是芽太小，而是他不再找了）。
