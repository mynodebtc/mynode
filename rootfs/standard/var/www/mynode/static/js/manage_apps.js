//
// These functions are used both by the manage_apps page and individual app pages
//

// ==========================================
// Manage running apps
// ==========================================
function restart(name, short_name) {
    if ( confirm("Are you sure you want to restart "+name+"?\n\nRestarting services like Bitcoin or LND may have side effects. If so, restart the device.") ) {
        $('#loading_spinner_message').text("Restarting...");
        $('#loading_spinner_overlay').fadeIn();
        window.location.href='/apps/restart-app?app='+short_name;
    }
}

function restart_app_via_api(name, short_name) {
    if ( confirm("Are you sure you want to restart "+name+"?") ) {
        $('#loading_spinner_message').text("Restarting...");
        $('#loading_spinner_overlay').fadeIn();
        $.get('/api/restart_app?app='+short_name)
            .done(function( data ) {
                if (data != "OK") {
                    alert("Error restarting app: "+data)
                }
                $('#loading_spinner_overlay').fadeOut();
            }
        );
    }
}

// ==========================================
// Manage app installations
// ==========================================
function upgrade(name, short_name) {
    if ( confirm("Are you sure you want to upgrade "+name+"? This will reboot your device.") ) {
        $('#loading_spinner_message').text("Upgrading...");
        $('#loading_spinner_overlay').fadeIn();
        window.location.href='/settings/reinstall-app?app='+short_name;
    }
}

function reinstall(name, short_name) {
    if ( confirm("Are you sure you want to re-install "+name+"? This will reboot your device.") ) {
        $('#loading_spinner_message').text("Re-installing...");
        $('#loading_spinner_overlay').fadeIn();
        window.location.href='/settings/reinstall-app?app='+short_name;
    }
}

function start_install(short_name) {
    $('#loading_spinner_message').text("Installing...");
    $('#loading_spinner_overlay').fadeIn();
    window.location.href='/settings/reinstall-app?app='+short_name;
}

// The rows of an app's access, as templates/includes/app_access.html shows them on the app pages
function make_access_table(access) {
    var table = $("<table>").addClass("info_table app_access_table");
    $.each(access.rows, function(i, row) {
        var state = $("<td>").addClass("app_access_state app_access_yes").text("\u2713 Yes");
        var cell = $("<td>");
        if (row.text) {
            cell.append( $("<span>").addClass("app_access_row_text").text(row.text) );
        }
        $.each(row.summary, function(j, item) {
            var tag = $("<span>").addClass("app_access_tag");
            tag.append( $("<i>").addClass(item.icon), document.createTextNode(item.text) );
            cell.append(tag);
        });
        if (row.details && row.details.length > 0) {
            var list = $("<ul>");
            $.each(row.details, function(j, line) {
                list.append( $("<li>").text(line) );
            });
            cell.append( $("<details>").addClass("app_access_details").append( $("<summary>").text("Details"), list ) );
        }
        table.append( $("<tr>").append( $("<th>").text(row.name), state, cell ) );
    });
    return table;
}

// Ask before installing, and list the app's permissions.
function install(name, short_name) {
    $.getJSON("/api/get_app_info", {app: short_name}).done(function(app) {
        var contents = $("<div>");
        if (app && app.access && app.access.rows) {
            contents.append( $("<p>").addClass("app_access_heading").text("App Permissions") );
            if (app.access.rows.length > 0) {
                contents.append( make_access_table(app.access) );
            }
            $.each([app.access.empty_text, app.access.level_text, app.access.login_text, app.access.note], function(i, text) {
                if (text) {
                    contents.append( $("<p>").addClass("app_access_note").text(text) );
                }
            });
        }
        contents.append( $("<p>").text("Installing will reboot your device.") );
        contents.dialog({
            title: "Install "+name,
            resizable: false,
            height: "auto",
            width: Math.min(720, $(window).width() - 20),
            modal: true,
            position: { my: "center top", at: "center top", of: window, collision: "none" },
            buttons: {
                "Install": function() {
                    $( this ).dialog( "close" );
                    start_install(short_name);
                },
                Cancel: function() {
                    $( this ).dialog( "close" );
                }
            },
            close: function() {
                $( this ).dialog( "destroy" ).remove();
            }
        });
    }).fail(function() {
        if ( confirm("Are you sure you want to install "+name+"? This will reboot your device.") ) { start_install(short_name); }
    });
}

function uninstall(name, short_name, return_page="") {
    openPasswordDialog("Uninstall "+name,
                       "Are you sure you want to uninstall "+name+"? Its data may be deleted. Enter your password to continue.",
                       "/settings/uninstall-app",
                       {"app": short_name, "return_page": return_page},
                       function() {
                           $('#loading_spinner_message').text("Uninstalling...");
                           $('#loading_spinner_overlay').fadeIn();
                       });
}

function remove_from_device(name, short_name) {
    if ( confirm("Are you sure you want to uninstall "+name+"? ") ) {
        $('#loading_spinner_message').text("Removing...");
        $('#loading_spinner_overlay').fadeIn();
        window.location.href='/settings/remove-app?app='+short_name;
    }
}

// ==========================================
// Toggle enable/disable functions
// ==========================================
function get_custom_enable_message(short_name) {
    message = "";
    if (short_name == "electrs") {
        message = "Enabling Electrum Server will take several days to fully sync for \
                   the first time. Your MyNode may run slowly during this period.";
    } else if (short_name == "vpn") {
        message = "Enabling VPN will set your IP to a static IP rather than a dynamic one via DHCP. \
                   The initial setup may take about an hour.";
    } else if (short_name == "dojo") {
        message = "Enabling Dojo for the first time will reboot your device and install Dojo.";
    }
    if (message != "") {
        message += "\n\n";
    }
    return message;
}

function toggleEnabled(short_name, full_name, enable, return_page="") {
    //enabled = application_data[short_name]["is_enabled"];
    //full_name = application_data[short_name]["name"];

    r = ""
    if (return_page != "") {
        r = "&return_page="+return_page
    }
    
    if ( !enable ) {
        // Disabling
        openConfirmDialog("confirm-dialog", 
                          "Disable "+full_name, 
                          "Are you sure you want to disable "+full_name+"?",
                           function(){
                                $( this ).dialog( "close" );
                                $('#loading_spinner_overlay').fadeIn();
                                window.location.href="/toggle-enabled?app="+short_name+r
                           });
    } else {
        custom_message = "";
        // Enabling
        openConfirmDialog("confirm-dialog", 
                          "Enable "+full_name, 
                          get_custom_enable_message(short_name) +
                          "Are you sure you want to enable "+full_name+"?",
                           function(){
                                $( this ).dialog( "close" );
                                $('#loading_spinner_overlay').fadeIn();
                                window.location.href="/toggle-enabled?app="+short_name+r
                           });
    }
}

// ==========================================
// Manage app storage (data_folder)
// ==========================================

function backup_data_folder_via_api(name, short_name) {
    if ( confirm("Are you sure you want to backup "+name+"? This will stop the app, backup data, and restart the app.") ) {
        $('#loading_spinner_message').text("Making backup...");
        $('#loading_spinner_overlay').fadeIn();
        $.get('/api/backup_data_folder?app='+short_name)
            .done(function( data ) {
                if (data != "OK") {
                    alert("Error backing up app data: "+data)
                }
                $('#loading_spinner_overlay').fadeOut();
            }
        );
    }
}

function restore_data_folder_via_api(name, short_name) {
    if ( confirm("Are you sure you want to restore "+name+"? This will stop the app, DELETE DATA, restore the backup files, and restart the app.") ) {
        $('#loading_spinner_message').text("Restoring...");
        $('#loading_spinner_overlay').fadeIn();
        $.get('/api/restore_data_folder?app='+short_name)
            .done(function( data ) {
                if (data != "OK") {
                    alert("Error restoring app data: "+data)
                }
                $('#loading_spinner_overlay').fadeOut();
            }
        );
    }
}

function reset_data_folder_via_api(name, short_name) {
    openPasswordDialog("Reset "+name,
                       "Are you sure you want to reset "+name+"? This will stop the app, RESET ALL THE APP DATA and start the app. Enter your password to continue.",
                       "/api/reset_data_folder",
                       {"app": short_name},
                       function() {
                           $('#loading_spinner_message').text("Resetting app...");
                           $('#loading_spinner_overlay').fadeIn();
                       });
}
// ==========================================
// Click handler for app action buttons: data-app-action with data-name, data-short-name
// and an optional data-return-page
// ==========================================
$(document).on("click", "[data-app-action]", function(event) {
    event.preventDefault();
    var e = $(this);
    var name = e.attr("data-name");
    var short_name = e.attr("data-short-name");
    var return_page = e.attr("data-return-page") || "";
    switch (e.attr("data-app-action")) {
        case "enable":                      toggleEnabled(short_name, name, true, return_page); break;
        case "disable":                     toggleEnabled(short_name, name, false, return_page); break;
        case "install":                     install(name, short_name); break;
        case "upgrade":                     upgrade(name, short_name); break;
        case "reinstall":                   reinstall(name, short_name); break;
        case "uninstall":                   uninstall(name, short_name, return_page); break;
        case "remove_from_device":          remove_from_device(name, short_name); break;
        case "restart":                     restart(name, short_name); break;
        case "restart_app_via_api":         restart_app_via_api(name, short_name); break;
        case "backup_data_folder_via_api":  backup_data_folder_via_api(name, short_name); break;
        case "restore_data_folder_via_api": restore_data_folder_via_api(name, short_name); break;
        case "reset_data_folder_via_api":   reset_data_folder_via_api(name, short_name); break;
    }
});
