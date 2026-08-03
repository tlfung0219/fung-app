/* Shared helpers for the server-rendered pages. */

function escapeHtml(value) {
    const div = document.createElement("div");
    div.textContent = value;
    return div.innerHTML;
}

/* Amounts arrive from the API as decimal strings ("10.00") so they never pass
   through a float. Format for display without parsing them into numbers. */
function formatMoney(amount, currency) {
    return `${amount} ${currency}`;
}

/* Turn an error response body into one readable line. The API returns either
   {"error": "message"} or {"error": [pydantic validation errors]}. */
async function errorMessage(response) {
    let body;
    try {
        body = await response.json();
    } catch (err) {
        return `Request failed (${response.status}).`;
    }

    const error = body.error;
    if (Array.isArray(error)) {
        return error
            .map(item => `${(item.loc || []).join(".")}: ${item.msg}`)
            .join("; ");
    }
    return error || `Request failed (${response.status}).`;
}

function showError(element, message) {
    element.textContent = message;
    element.hidden = !message;
}
