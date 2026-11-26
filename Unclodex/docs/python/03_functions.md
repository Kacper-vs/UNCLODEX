# Functions

A function is a named block of code you can reuse.

```python
def greet(name, excited=False):
    text = "Hello, " + name
    if excited:
        text += "!"
    return text

print(greet("Kacper"))
print(greet("Kacper", excited=True))
```

- `def` defines it, `return` hands a value back.
- `excited=False` is a default value, so that argument is optional.
- Indentation (4 spaces) shows what belongs inside the function.
- A function with no `return` gives back `None`.
