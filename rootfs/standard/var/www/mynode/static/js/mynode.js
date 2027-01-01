// Dialog contents: a string is shown as text (blank lines separate paragraphs), and an
// element is shown as it is
function dialog_contents(message) {
    if (typeof message === "string") {
        return $("<p>").css("white-space", "pre-line").text(message);
    }
    return $("<p>").append(message); // html-ok: an element here, strings take the branch above
}

// Open info dialog
function openInfoDialog(divid, title, message) {
    $("#"+divid).empty().append(dialog_contents(message))
    info_dialog = $("#"+divid).dialog({
        title: title,
        resizable: false,
        height: "auto",
        width: 600,
        modal: true,
        position: { my: "center top", at: "center top", of: window, collision: "none" },
        buttons: {
            "OK": function() {
                $( this ).dialog( "close" );
            }
        }
    });
    info_dialog.dialog("open");
}

// Open confirm dialog
function openConfirmDialog(divid, title, message, okFunction) {
    $("#"+divid).empty().append(dialog_contents(message))
    confirm_dialog = $( "#"+divid ).dialog({
        title: title,
        resizable: false,
        height: "auto",
        width: 600,
        modal: true,
        position: { my: "center top", at: "center top", of: window, collision: "none" },
        buttons: {
            "OK": okFunction,
            Cancel: function() {
                $( this ).dialog( "close" );
            }
        }
    });
}

// Confirm, then start the upgrade to the next Debian release (Settings and the home page)
function confirmOsReleaseUpgrade(nextVersion, nextCodename) {
    var okFunction = function() {
        window.location.href="/settings/upgrade-os-release"
    }
    openConfirmDialog("confirm-dialog",
                      "Upgrade OS",
                      "This will upgrade the operating system to Debian " + nextVersion + " (" + nextCodename + "), " +
                      "reinstall your apps for it, and reboot your device. Your data drive is not changed.\n\n" +
                      "This can take several hours. Your node is offline until it finishes. " +
                      "Do not turn off your device while it runs.\n\n" +
                      "Would you still like to upgrade the OS?",
                      okFunction)
}

// Confirm, then install available OS package updates (Settings and the home page)
function confirmOsPackagesUpgrade() {
    var okFunction = function() {
        window.location.href="/settings/upgrade-os-packages"
    }
    openConfirmDialog("confirm-dialog",
                      "Upgrade OS Packages",
                      "This will install available updates for the operating system packages and reboot your device. It does not upgrade MyNode itself.\n\n" +
                      "Would you still like to upgrade the OS packages?",
                      okFunction)
}

// Ask for the admin password, then POST it with the given fields to action
function openPasswordDialog(title, message, action, fields={}, onSubmit=null) {
    var form = $("<form>", {method: "POST", action: action});
    form.append($("<p>").text(message));
    form.append($("<b>").text("Password:"), $("<br>"));
    form.append($("<input>", {type: "password", name: "password", "class": "text ui-widget-content ui-corner-all"}));
    $.each(fields, function(name, value) {
        form.append($("<input>", {type: "hidden", name: name, value: value}));
    });
    // Allow form submission with keyboard without duplicating the dialog button
    form.append($("<input>", {type: "submit", tabindex: -1, style: "position:absolute; top:-1000px"}));
    form.on("submit", function() {
        if (onSubmit) {
            onSubmit();
        }
    });
    $("<div>").append(form).appendTo("body").dialog({
        title: title,
        resizable: false,
        height: "auto",
        width: 600,
        modal: true,
        position: { my: "center top", at: "center top", of: window, collision: "none" },
        buttons: {
            "OK": function() {
                form.trigger("submit");
            },
            Cancel: function() {
                $( this ).dialog( "close" );
            }
        },
        close: function() {
            $( this ).dialog( "destroy" ).remove();
        }
    });
}

// Ask for the admin password, then POST it with the given fields to url and pass the returned
// value to onValue. The value is never in the page until then.
function openRevealDialog(url, fields, onValue) {
    var form = $("<form>");
    var password = $("<input>", {type: "password", "class": "text ui-widget-content ui-corner-all"});
    var error = $("<p>", {"class": "red_text"}).hide();
    form.append($("<p>").text("Please enter your password to show this."));
    form.append($("<b>").text("Password:"), $("<br>"), password, error);
    // Allow form submission with keyboard without duplicating the dialog button
    form.append($("<input>", {type: "submit", tabindex: -1, style: "position:absolute; top:-1000px"}));
    var dialog = $("<div>").append(form).appendTo("body").dialog({
        title: "Enter Password",
        resizable: false,
        height: "auto",
        width: 600,
        modal: true,
        position: { my: "center top", at: "center top", of: window, collision: "none" },
        buttons: {
            "Show": function() {
                form.trigger("submit");
            },
            Cancel: function() {
                $( this ).dialog( "close" );
            }
        },
        close: function() {
            $( this ).dialog( "destroy" ).remove();
        }
    });
    form.on("submit", function(event) {
        event.preventDefault();
        $.post(url, $.extend({password: password.val()}, fields))
            .done(function(data) {
                if (data["value"] == null) {
                    error.text(data["error"] || "Error").show();
                    password.val("");
                    return;
                }
                dialog.dialog( "close" );
                onValue(data["value"]);
            })
            .fail(function() {
                error.text("Request failed").show();
            });
    });
}

// A secret shown on request: <span class="reveal_secret" data-secret="..." [data-app="..."] [data-url="..."]>
// holding a .reveal_secret_button and a hidden .reveal_secret_value with .reveal_secret_text and
// an optional .reveal_secret_copy icon
$(document).on("click", ".reveal_secret_button", function() {
    var container = $(this).closest(".reveal_secret");
    var fields = {};
    if (container.attr("data-secret")) {
        fields["secret"] = container.attr("data-secret");
    }
    if (container.attr("data-app")) {
        fields["app"] = container.attr("data-app");
    }
    openRevealDialog(container.attr("data-url") || "/api/reveal_secret", fields, function(value) {
        container.find(".reveal_secret_text").text(value);
        container.find(".reveal_secret_button").hide();
        container.find(".reveal_secret_copy").toggle(!!(navigator.clipboard && window.isSecureContext));
        container.find(".reveal_secret_value").show();
    });
});
$(document).on("click", ".reveal_secret_copy", function() {
    var icon = $(this);
    var text = icon.closest(".reveal_secret").find(".reveal_secret_text").text();
    function showResult(message) {
        if ($("#alert_popup").length) {
            showAlertPopup("alert_popup", message);
        } else {
            icon.attr("title", message);
        }
    }
    navigator.clipboard.writeText(text).then(function() {
        showResult("Copied!");
    }, function() {
        showResult("Copy failed!");
    });
});

// Show alert popup with contents
function showAlertPopup(divid, message) {
    $("#"+divid).empty().append($("<b>").text(message));
    $("#"+divid).show().delay(3000).fadeOut();
}

// Check if using tor
function is_using_tor() {
    if (location.hostname.includes(".onion")) {
        return true;
    }
    return false;
}

// Opens another site, such as an app, in a new tab that is not told about this page
function open_site_in_new_tab(url, rel="noopener noreferrer") {
    $("<a>", {href: url, target: "_blank", rel: rel})[0].click();
}

// Open new tab
function open_new_mynode_tab(port, protocol="same") {
    hostname=location.hostname
    if (protocol == "same") {
        protocol = location.protocol
    } else if (protocol == "http" || protocol == "https") {
        protocol = protocol + ":"
    }
    url = protocol+'//'+hostname+':'+port
    open_site_in_new_tab(url);
}

// Open app in new tab. An app with only one of the two ports is opened on that one.
function open_app_in_new_tab(http_port, https_port="NA", path="/") {
    var has_port = function(port) { return /^[0-9]+$/.test(port); };
    var use_https = has_port(https_port) && (location.protocol == "https:" || !has_port(http_port));
    var port = use_https ? https_port : http_port;
    var url = (use_https ? "https" : "http")+'://'+location.hostname+':'+port+path;
    if (is_using_tor()) {
        // Our own page, which leads to the app's own onion address
        open_site_in_new_tab("/open-app/"+port+"?next="+encodeURIComponent(path), "noopener");
        return;
    }
    open_site_in_new_tab(url);
}
// Click handlers for elements marked with data-* attributes. Pages do not use inline
// onclick handlers, so they work under the Content Security Policy.
$(document).on("click", "[data-open-app]", function(event) {
    event.preventDefault();
    var e = $(this);
    open_app_in_new_tab(e.attr("data-http-port"), e.attr("data-https-port"));
});
$(document).on("click", "[data-open-mynode-tab]", function(event) {
    event.preventDefault();
    open_new_mynode_tab($(this).attr("data-open-mynode-tab"), $(this).attr("data-protocol"));
});
$(document).on("click", "[data-use-https]", function(event) {
    event.preventDefault();
    location.href = 'https:' + window.location.href.substring(window.location.protocol.length);
});
$(document).on("click", "[data-href]", function(event) {
    event.preventDefault();
    window.location = $(this).attr("data-href");
});
