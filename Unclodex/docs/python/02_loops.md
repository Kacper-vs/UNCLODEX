# Loops

Repeat code without copy-pasting it.

```python
for i in range(3):
    print(i)          # 0, 1, 2

fruits = ["apple", "pear"]
for fruit in fruits:
    print(fruit)

n = 0
while n < 3:
    n += 1
```

- `for` goes through every item in a sequence.
- `while` repeats until its condition is false. Make sure it can end.
- `break` stops the loop, `continue` skips to the next round.
- `range(3)` gives 0, 1, 2 (it stops *before* 3).
