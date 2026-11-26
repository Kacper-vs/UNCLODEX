# Pointers

A pointer stores the memory address of another variable.

```c
int x = 5;
int *p = &x;     // p holds the address of x

printf("%d\n", *p);   // 5  (read through the pointer)
*p = 10;              // x is now 10
```

- `&x` means "address of x".
- `*p` means "the value at the address in p".
- Never use a pointer that does not point at valid memory.
