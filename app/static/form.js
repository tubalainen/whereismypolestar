// Keeps the order form only in this browser (localStorage). Nothing is sent anywhere except
// the form post that computes the estimate.
(function () {
  "use strict";
  var KEY = "wimp.order.v1";
  var form = document.getElementById("order-form");
  if (!form) return;

  function read() {
    try {
      return JSON.parse(window.localStorage.getItem(KEY) || "null");
    } catch (e) {
      return null;
    }
  }

  function save() {
    var data = {};
    Array.prototype.forEach.call(form.elements, function (el) {
      if (el.name) data[el.name] = el.value;
    });
    try {
      window.localStorage.setItem(KEY, JSON.stringify(data));
    } catch (e) {
      /* storage unavailable: the form still works */
    }
  }

  // Prefill only when the server did not render values (a fresh visit, not a post-back).
  var hasValues = Array.prototype.some.call(form.elements, function (el) {
    return el.name && el.value;
  });
  var saved = read();
  if (saved && !hasValues) {
    Object.keys(saved).forEach(function (name) {
      var el = form.elements.namedItem(name);
      if (el && typeof saved[name] === "string") el.value = saved[name];
    });
  }

  // After a successful estimate, show "/" in the address bar so a reload does not ask to resend
  // the form; the values come back from localStorage.
  if (document.getElementById("result") && window.history.replaceState) {
    window.history.replaceState(null, "", "/");
  }

  form.addEventListener("submit", save);
  form.addEventListener("change", save);

  document.getElementById("clear-data").addEventListener("click", function () {
    try {
      window.localStorage.removeItem(KEY);
    } catch (e) {
      /* ignore */
    }
    Array.prototype.forEach.call(form.elements, function (el) {
      if (el.name) el.value = "";
    });
    var result = document.querySelector(".result");
    if (result) result.remove();
    var errors = document.querySelector(".errors");
    if (errors) errors.remove();
  });
})();
