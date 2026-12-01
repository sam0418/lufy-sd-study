"""Time the reply generator on LUFY-shaped prompts (same system/user messages as
lufy/generate.py), and show the replies so you can see whether it uses the memory.

    python -m study.bench_generator gemma        # free, local
    python -m study.bench_generator gpt-4o       # costs a few cents
"""
import sys
import time

from . import generator

NAME = "Amos"
SUMMARY = ("Amos is a 24-year-old master's student from Malaysia studying robotics at Osaka University. "
           "He likes cooking Malaysian food and plays badminton on weekends.")
MEMORY = ('utterance by LUFY: "What did you cook last weekend?", '
          'response by Amos: "I made nasi lemak for my lab mates, they loved it."')
TURNS = ["I'm so tired, my experiment failed again today.",
         "Yeah, the robot arm keeps dropping the cup. Maybe I'll cook something tonight to relax.",
         "Good idea! What should I make?",
         "My mom used to make that for me when I was a kid.",
         "Do you remember what I cooked for my lab mates?"]  # answer is only in MEMORY


def prompt(context):
    return (f"Now you will play the role of AI friend for a user. You will be given the conversation history "
            f"and the relevant memory, you are able to use those information effectively to generate a response. "
            f"Here is the summary of the conversation you had in the past with {NAME}: {SUMMARY}. "
            f"Here is the recent utterances between you (LUFY) and {NAME}: {context}, and the memory most "
            f"relevant to the {NAME}'s current utterance is: {MEMORY}. Remember to make the response casual "
            f"like a real friend. Make the response in less than 50 words. ")


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "gemma"
    c = generator.GeneratorClient(name)
    times = []
    for t in TURNS:
        t0 = time.time()
        r = c.chat.completions.create(model="gpt-4o", messages=[
            {"role": "system", "content": "You are an AI friend, LUFY."},
            {"role": "user", "content": prompt(t)}])
        times.append(time.time() - t0)
        print(f"[{times[-1]:.1f}s] {t}\n  -> {r.choices[0].message.content.strip()}\n")
    warm = times[1:] or times
    print(f"{name} ({c.model}): first {times[0]:.1f}s, then mean {sum(warm) / len(warm):.1f}s per reply")


if __name__ == "__main__":
    main()
