# Variables

```javascript
const name = "Kacper";   // cannot be reassigned
let score = 0;           // can change
score = score + 1;
console.log(name, score);
```

- Prefer `const`; use `let` only when the value must change.
- Avoid `var`, it is the old way and has confusing scoping.
- Types: string, number, boolean, `null`, `undefined`, object, array.
- Use `camelCase` for names, like `userName`.
