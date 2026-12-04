// Keeps the order form in this browser (localStorage) only when the user ticks "Remember my
// answers". Without that, nothing is written to the device (ePrivacy: storage needs consent
// unless strictly necessary). Nothing is sent anywhere except the form post that computes the
// estimate.
(function () {
  "use strict";
  var KEY = "wimp.order.v2";
  // v1 saved every visit without asking; remove what it left behind.
  var OLD_KEYS = ["wimp.order.v1"];
  var form = document.getElementById("order-form");
  if (!form) return;
  var remember = document.getElementById("remember-me");

  function storage() {
    try {
      return window.localStorage;
    } catch (e) {
      return null;
    }
  }

  function read() {
    var s = storage();
    if (!s) return null;
    try {
      return JSON.parse(s.getItem(KEY) || "null");
    } catch (e) {
      return null;
    }
  }

  function forget() {
    var s = storage();
    if (!s) return;
    try {
      s.removeItem(KEY);
    } catch (e) {
      /* ignore */
    }
  }

  function save() {
    if (!remember || !remember.checked) return;
    var s = storage();
    if (!s) return;
    var data = {};
    Array.prototype.forEach.call(form.elements, function (el) {
      if (el.name) data[el.name] = el.value;
    });
    try {
      s.setItem(KEY, JSON.stringify(data));
    } catch (e) {
      /* storage unavailable: the form still works */
    }
  }

  var s = storage();
  if (s) {
    OLD_KEYS.forEach(function (k) {
      try {
        s.removeItem(k);
      } catch (e) {
        /* ignore */
      }
    });
  }

  var saved = read();
  if (remember) remember.checked = !!saved;

  // Prefill only when the server did not render values (a fresh visit, not a post-back).
  var hasValues = Array.prototype.some.call(form.elements, function (el) {
    return el.name && el.value;
  });
  if (saved && !hasValues) {
    Object.keys(saved).forEach(function (name) {
      var el = form.elements.namedItem(name);
      if (el && typeof saved[name] === "string") el.value = saved[name];
    });
  }

  // After a successful estimate, show "/" in the address bar so a reload does not ask to resend
  // the form.
  if (document.getElementById("result") && window.history.replaceState) {
    window.history.replaceState(null, "", "/");
  }

  // Switching language on a result or error page: remember the choice (the link sets the
  // cookie), then post the form again so the estimate or the entered values are not lost.
  Array.prototype.forEach.call(document.querySelectorAll(".lang-switch a"), function (link) {
    link.addEventListener("click", function (event) {
      var posted = document.getElementById("result") || document.querySelector(".errors");
      if (!posted || !window.fetch) return;
      event.preventDefault();
      fetch(link.href, { credentials: "same-origin" }).then(
        function () {
          form.submit();
        },
        function () {
          window.location.href = link.href;
        }
      );
    });
  });

  form.addEventListener("submit", save);
  form.addEventListener("change", function (event) {
    if (event.target === remember && !remember.checked) {
      forget();
      return;
    }
    save();
  });

  document.getElementById("clear-data").addEventListener("click", function () {
    forget();
    if (remember) remember.checked = false;
    Array.prototype.forEach.call(form.elements, function (el) {
      if (el.name) el.value = "";
    });
    var result = document.querySelector(".result");
    if (result) result.remove();
    var errors = document.querySelector(".errors");
    if (errors) errors.remove();
  });
})();
