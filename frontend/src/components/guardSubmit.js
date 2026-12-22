/**
 * Wraps a form's onSubmit handler: while the promise it returns is pending, a second submit (double
 * click, Enter pressed twice) is ignored, so the operation cannot be sent twice.
 */
const pendingForms = new WeakSet();

export function guardSubmit(handler) {
  return (event) => {
    const form = event.currentTarget;
    if (pendingForms.has(form)) {
      event.preventDefault();
      return undefined;
    }
    const result = handler(event);
    if (result && typeof result.then === 'function') {
      pendingForms.add(form);
      form.setAttribute('aria-busy', 'true');
      Promise.resolve(result).catch(() => {}).finally(() => {
        pendingForms.delete(form);
        form.removeAttribute('aria-busy');
      });
    }
    return result;
  };
}
