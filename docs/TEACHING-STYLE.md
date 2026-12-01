# How naadan.ai explains concepts

The user's shared [Django review example](https://chatgpt.com/share/6b0d1540-e8bc-83ee-b57e-49e84eb79778)
is the reference for the teaching approach. The application uses one common
Chat policy for the laptop and phone rather than separate, inconsistent prompts.

For a concept question, the default **Step by step** style asks the local model to
provide a simple meaning, a concrete example, and an explanation of how and why
it works. Comparisons can use small tables. Programming examples use fenced code
and explanations of each meaningful line. Practical lessons include ordered
steps, expected results, and a way to check the work. A brief review answer and
practice question help the learner explain the topic independently.

**Short answers** keeps ordinary answers brief. **Detailed lessons** develops the
intuition, prerequisites, practical examples, mistakes and review practice. An
explicit user instruction takes priority over the selected depth. A greeting or
request for only JSON should not acquire a full lesson template.

The shared policy is implemented in `local_foundry/teaching.py`. Its
`build_chat_messages(history, style='guided')` function prepends application-owned
guidance and preserves every original message, including existing safety and
memory boundaries. It is intended for ordinary Chat requests, not strict Work
planning or tool-agent prompts.

Teaching guidance does not give the model new tools or knowledge. The local
model can still give an incorrect explanation. Examples must be labelled as
expected results unless the application actually ran them. Text checklists and
quiz questions do not imply working interactive widgets. No claim is made that
the model matches ChatGPT's accuracy or reasoning.

`scripts/teaching_smoke.py` runs real local-model examples and records the raw
answers, timing and structural checks. Those checks establish whether selected
formatting appeared; they do not establish full factual accuracy. The script
does not download models, execute generated code or send prompts to a cloud AI.
