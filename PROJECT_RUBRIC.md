Project
The project is your opportunity to demonstrate what you have learned in an experiential fashion. You will build a data pipeline of your own choosing — your data, your question, your design. There is no required topic or tech stack beyond the minimum requirements below; creativity is encouraged.

Because AI tools are permitted in this course, the project is graded on what you can show you understand, not only on what you built. That is why the submission includes two short videos alongside your code. A polished pipeline you cannot explain will earn less than a simpler one you understand thoroughly.

Minimum Requirements
Your pipeline should:

Acquire data with code from at least one source (files, a web API, web scraping, etc.).

Transform the data using techniques from the course (e.g. cleaning, merging, reshaping, string/date handling).

Save its output in a format suitable for downstream use.

Feed a simple visualization or dashboard that shows the output is useful.

Show how you got there. Your code base should be more than the end product: the steps along the way (early attempts, experiments, intermediate versions) should be saved, either in folders or in your git commit history. The final version should be production-quality (e.g. organized into functions/modules, with error handling, tests where sensible, and secrets kept out of code). The more course techniques you use appropriately and can explain, the higher your grade. Choosing a technique because it fits the problem matters more than using as many as possible.

What to Turn In
Submit the following in the Blackboard project dropbox by the due date (see the Class Schedule / registrar final exam schedule):

GitHub repository link containing:

Your final code, plus the work that led to it (in folders and/or commit history)

A README.md with: a one-paragraph description of the project, how to install and run it, the data sources used, and an AI use statement (which tools you used and what you used them for, per the course AI policy)

Video 1 — Overview & Demo (3 minutes, hard limit). Screen recording with narration.

Video 2 — Reflection (7 minutes, hard limit). You must be on camera (picture-in-picture with your screen is ideal). Post videos as links I can open without requesting access (e.g. unlisted YouTube, Panopto, or a OneDrive/Google Drive link shared with view access).

Video time limits are hard limits. I stop each video at the time limit (3:00 for Video 1, 7:00 for Video 2). Your grade is based only on what is presented before that mark; anything after it is not watched and earns no credit. Plan and rehearse so you cover every required item within the time.

Video 1 — Overview & Demo (3 min hard limit)
The purpose of this video is to make sure I evaluate your project the way you intended it. Cover:

The problem: what question does your pipeline answer, and for whom?

The data: where it comes from and how you get it.

The demo: run the pipeline end to end, then show the output and the visualization/dashboard, and explain what it tells us. If part of your pipeline takes a while to run (e.g. scraping or slow API calls), you may cut or speed up the waiting time in your video. Do not fake or stage the output.

Video 2 — Reflection (7 min hard limit, on camera)
The purpose of this video is for you to demonstrate what you learned. Speak in your own words; using notes or talking points is fine, but do not read a script. Address each of the following:

Approach. How did you go about building this? Why these data sources and techniques? What did you try that did not work?

Code walkthrough. Show your code on screen and walk through at least three meaningful parts. For each, explain what it does, why you did it that way, and which course concept it reflects (for example: merge vs. concat, melt/pivot, apply with lambdas, API requests with error handling or caching, Playwright locators, Streamlit state/caching, FastAPI endpoints, Plotly/Folium visualizations).

How the code evolved. Using your commit history or saved folders, show how the code changed from early attempts to the final version. What did you change along the way, and why do those changes make the final code more production-ready?

AI use. What did you use AI for? Describe at least one time the AI’s output was wrong, incomplete, or needed changing, and how you found and fixed it.

Gap analysis. What are the weaknesses of your final product (data quality, edge cases, error handling, testing, scalability, usability)? What would you improve next, and in what order? I may ask to meet briefly with you to walk through your code if anything in your submission needs clarification.

Project Rubric (20 points)
Part A — The Pipeline (8 pts)

Criterion

Pts

Full credit

Partial credit

No credit

A1. Runs and is reproducible

2

Runs end to end from the README instructions without fixes; README is complete, including the AI use statement (2)

Runs with minor fixes or missing steps; README incomplete (1)

Does not run, or no README (0)

A2. Course techniques, appropriately applied

3

Several techniques from different units, each a good fit for the problem and explained in the reflection (3)

A few techniques, or some are a poor fit or not explained (1–2)

Little evidence of course techniques (0)

A3. Development history and production quality

2

Folders or commit history clearly show the steps toward the final product; final code is organized into functions/modules with error handling and sensible structure (2)

Little evidence of the work along the way, or the final code is not production-quality (1)

Only the end product, with no development history and no production structure (0)

A4. Output and visualization

1

Visualization or dashboard built from pipeline output demonstrates its usefulness (1)

—

Missing or not connected to pipeline output (0)

Part B — Video 1: Overview & Demo (3 pts)

Criterion

Pts

Full credit

Partial credit

No credit

B1. Intent

1

Problem, audience, and data sources are clearly stated (1)

—

Unclear or missing (0)

B2. Live demo

2

Pipeline runs end to end on video; output and visualization are shown and interpreted (2)

Partial run, or output shown without interpretation (1)

No demo (0)

Part C — Video 2: Reflection (9 pts)

Criterion

Pts

Full credit

Partial credit

No credit

C1. Approach and AI use

2

Explains and justifies choices, including dead ends; candidly describes AI use with a specific example of correcting or adapting AI output (2)

Describes what was done with little justification, or AI use is vague (1)

Missing (0)

C2. Code walkthrough and course connections

4

Walks through 3+ meaningful parts of the code on screen, in own words, using correct course terminology; clearly explains why, not just what; explains how the code evolved (4)

Explanations are mostly what rather than why, use little course terminology, or cover fewer than 3 parts (2–3)

Superficial, read from a script, or unable to explain own code (0–1)

C3. Gap analysis

2

Identifies specific, honest weaknesses and a prioritized plan for improvement (2)

Weaknesses are generic (“add more features”) or improvements are not tied to them (1)

Missing (0)

C4. On camera, own words

—

Required. Reflections not on camera, or not in the student’s own words, will receive no credit for Part C.

Time limits apply to Parts B and C: only content presented before 3:00 (Video 1) and 7:00 (Video 2) is graded.

How the parts work together: A technique only earns credit in A2 if you demonstrate understanding of it in your reflection. Code you cannot explain counts as code you did not write.