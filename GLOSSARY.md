# Source-grounded research assistant

It answers questions from an authorised collection of scholarly documents, and refuses when that
collection lacks the evidence.

## Language

**Run record**:
What is kept of one question asked from a **shell**: the question, the passages found, the answer,
refusal or error, and the model and prompt that produced it.
_Avoid_: log entry, history item

**Shell**:
A place a researcher asks a question from: the web UI, the single-question command or the
interactive loop. The evaluation and the article writer are not shells.
_Avoid_: client, frontend

**Conversation**:
The **run records** shown together: all those of one document, or all those asked of several sources.
_Avoid_: session, chat history

**Refusal**:
An answer that says the collection lacks the evidence. It is a statement about the collection, and
correct behaviour.
_Avoid_: failure, no answer

**Failed question**:
A question the system could not finish, because retrieval or the model failed, or because what came
back could not be read as an answer. Neither a **refusal** nor an answer that failed validation.
_Avoid_: error, refusal

**Gap**:
A part of the question the collection does not cover, as the answer states it. It supports no claim.
_Avoid_: limitation

**Reading**:
An answer's parts as a reader is given them, with notes numbered and no evidence handle left.
_Avoid_: rendering, view
