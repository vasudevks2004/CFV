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

**Quick answer** keeps ordinary answers brief. **Detailed lesson** develops the
intuition, prerequisites, practical examples, mistakes and review practice. An
explicit user instruction takes priority over the selected depth. A greeting or
request for only JSON should not acquire a full lesson template.

## Per-chat answer preferences in 1.3.0

For a broad request such as “Teach me Django,” Chat can offer one framing
question when no useful preference is already known. Its choices are **Quick
answer**, **Step by step with examples**, **Detailed lesson with visuals and
practice**, and **Skip**. Choosing a suggestion prepares a draft; press **Send**
to continue the original topic. An existing unsent draft is preserved. A
natural-language reply such as “I'm a beginner; use bullet points and an everyday
example” also resolves the offer. This question does not make a model request.

After sending a choice or Skip, Chat stops asking framing questions for that conversation.
Sending a different question instead of answering the offer marks it skipped and
answers the new topic with the current defaults. An unanswered offer survives
restart so its original topic can still be continued. Simple facts, greetings,
urgent requests, specific comparisons and explicit framing or code/JSON-only
requests are answered directly. This does not suppress clarification genuinely
needed to complete a task.

The **Answer style · Change** editor controls five presentation choices: approach,
length, familiarity, examples and diagrams. Feedback such as “too long,” “more
examples” or “no diagrams” updates this chat's defaults. Bullet-point or paragraph
preferences can also be retained from natural-language feedback. An explicit
instruction in the latest message overrides saved defaults; a one-off code or
JSON-only request does not force that output format on later answers. Asking how
Django views return JSON is a topic question, not an instruction to output only
JSON.

Profiles are saved locally per conversation. **Use for new chats** explicitly
copies a default for future chats; existing chats keep their own snapshot. An
editor opened before the first message creates a new chat for that choice when
saved. These settings do not write approved personal memory, store inferred
personal facts, add tools or authorize actions. Deleting a chat clears its
preference state before an identifier can be reused. The laptop and phone share
this backend state, and Android caches it with its protected conversation data.

[The preference module](../local_foundry/answer_preferences.py) owns the bounded
profile and the durable unknown/asked/resolved/skipped flow.
[The teaching module](../local_foundry/teaching.py) supplies the saved
profile as presentation guidance while preserving the original messages and
existing safety/memory boundaries.

## Visual explanations

The second [shared visual example](https://chatgpt.com/share/6b0ef2b2-8aec-83ee-be8c-e694d6c21e01)
is the reference for inline diagrams. Chat can display named flows with rounded
steps, arrows and short outcome notes directly among the explanation and code.
The desktop uses horizontal flows when space permits; compact windows and the
Android app stack steps vertically. Both use local native views. **Show visually**
prepares a follow-up draft without sending it or replacing an existing draft.
Long diagrams can be expanded to inspect every step and collapsed for a compact
reading view. Full-message copy retains the complete original source in either
state. A saved no-diagram preference suppresses rendered visual blocks unless a
new explicit instruction asks for a visual.

For the Django render/redirect comparison, a reviewed illustrative diagram is
used when the model supplies that comparison or omits its diagram. It distinguishes a rendered HTML response
from a redirect response followed by the browser's new request. Example paths
describe a lesson, not files or requests inspected on the user's computer.
General process diagrams come from the model and can contain factual mistakes.
Explicit no-diagram and code/JSON-only requests skip the reviewed fallback.

`local_foundry/lesson_visuals.py` validates the bounded `naadan-visual` fenced
JSON format. It permits only a version, title and 1–3 flows with 2–6 short text
steps each. Unknown fields, duplicate keys, malformed data and oversized labels
are rejected. Labels remain literal text; a diagram cannot load a URL, execute
HTML/JavaScript, call tools or grant permissions. Full-message copy preserves
the source. A malformed diagram retains a safe text/code fallback.
The delivery layer also recognizes this exact schema when the model labels it
`json`. Up to nine model flow groups can be split into at most three bounded
diagram blocks, preserving every group. Ordinary JSON examples stay code, and
this normalization does not make another model request.

The shared `build_chat_messages(history, style='guided', profile=...)` function
prepends application-owned guidance for ordinary Chat. Strict Work planning and
tool-agent prompts retain their own contracts.

Teaching guidance does not give the model new tools or knowledge. The local
model can still give an incorrect explanation. Examples must be labelled as
expected results unless the application actually ran them. Text checklists and
quiz questions do not imply working interactive widgets. No claim is made that
the model matches ChatGPT's accuracy or reasoning.

`scripts/teaching_smoke.py` runs real local-model examples and records the raw
answers, timing and structural checks. Those checks establish whether selected
formatting appeared; they do not establish full factual accuracy. The script
does not download models, execute generated code or send prompts to a cloud AI.
