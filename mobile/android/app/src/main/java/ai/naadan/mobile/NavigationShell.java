package ai.naadan.mobile;

import android.app.AlertDialog;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/** NavigationShell responsibilities extracted from the existing activity. */
final class NavigationShell extends MobileComponent {
    FrameLayout content;
    TextView headerTitle;
    ImageView brandLogo;
    Button backButton;

    NavigationShell(MobileSession session) {
        super(session);
    }

    void buildShell() {
        boolean systemDark =
                (activity.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
                        == Configuration.UI_MODE_NIGHT_YES;
        boolean dark = AppPreferences.from(activity).dark(systemDark);
        session.widgets.appearance(dark);
        activity.getWindow().setBackgroundDrawable(new ColorDrawable(session.widgets.bg));
        activity.getWindow().setStatusBarColor(session.widgets.bg);
        activity.getWindow().setNavigationBarColor(session.widgets.bg);
        activity.getWindow()
                .getDecorView()
                .setSystemUiVisibility(
                        dark
                                ? 0
                                : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                                        | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        LinearLayout shell =
                (LinearLayout)
                        android.view.LayoutInflater.from(session.widgets.context)
                                .inflate(
                                        R.layout.main_shell,
                                        (android.view.ViewGroup) activity.findViewById(android.R.id.content),
                                        false);
        shell.setOnApplyWindowInsetsListener(
                (view, insets) -> {
                    view.setPadding(
                            insets.getSystemWindowInsetLeft(),
                            insets.getSystemWindowInsetTop(),
                            insets.getSystemWindowInsetRight(),
                            insets.getSystemWindowInsetBottom());
                    return insets;
                });
        backButton = shell.findViewById(R.id.main_back);
        brandLogo = shell.findViewById(R.id.main_logo);
        headerTitle = shell.findViewById(R.id.main_header_title);
        content = shell.findViewById(R.id.main_content);
        Button newChat = shell.findViewById(R.id.main_new_chat);
        Button menu = shell.findViewById(R.id.main_menu);
        for (Button action : new Button[] {backButton, newChat, menu})
            session.widgets.decorate(action, false);
        backButton.setPadding(0, 0, 0, 0);
        menu.setPadding(0, 0, 0, 0);
        backButton.setOnClickListener(view -> session.chat.showChat());
        newChat.setOnClickListener(view -> session.actions.newChat());
        menu.setOnClickListener(view -> showMenu());
        if (session.widgets.largeText()) {
            LinearLayout row = shell.findViewById(R.id.main_header_row);
            FrameLayout header = shell.findViewById(R.id.main_header_actions);
            row.removeView(newChat);
            header.addView(newChat, new FrameLayout.LayoutParams(-1, -2));
        }
        if (android.os.Build.VERSION.SDK_INT >= 28) headerTitle.setAccessibilityHeading(true);
        activity.setContentView(shell);
        session.shell.updateNavigation();
    }

    void showMenu() {
        LinearLayout items = session.widgets.vertical();
        items.setPadding(
                session.widgets.dp(12), session.widgets.dp(4), session.widgets.dp(12), session.widgets.dp(8));
        items.setBackgroundColor(session.widgets.bg);
        AlertDialog dialog =
                new AlertDialog.Builder(session.widgets.context)
                        .setView(items)
                        .setNegativeButton(activity.getString(R.string.main_close), null)
                        .create();
        items.addView(
                session.widgets.quietButton(
                        activity.getString(R.string.main_search_chats),
                        view -> {
                            dialog.dismiss();
                            session.history.showHistory();
                        }));
        items.addView(
                session.widgets.quietButton(
                        activity.getString(R.string.main_sites_build_a_website),
                        view -> {
                            dialog.dismiss();
                            session.lifecycle.showSites();
                        }));
        items.addView(
                session.widgets.quietButton(
                        activity.getString(R.string.main_connect_laptop),
                        view -> {
                            dialog.dismiss();
                            session.connection.showConnect(null);
                        }));
        if (session.offline != null && session.offline.outbox().length() > 0)
            items.addView(
                    session.widgets.quietButton(
                            activity.getString(R.string.main_outbox, session.offline.outbox().length()),
                            view -> {
                                dialog.dismiss();
                                session.actions.showOutbox();
                            }));
        if (modelState.conversationId != 0)
            items.addView(
                    session.widgets.quietButton(
                            activity.getString(R.string.main_delete_chat),
                            view -> {
                                dialog.dismiss();
                                session.actions.confirmDelete(modelState.conversationId);
                            }));
        boolean dark = session.widgets.bg == Color.parseColor("#212121");
        items.addView(
                session.widgets.quietButton(
                        dark
                                ? activity.getString(R.string.main_appearance_dark_use_light)
                                : activity.getString(R.string.main_appearance_light_use_dark),
                        view -> {
                            dialog.dismiss();
                            AppPreferences.from(activity).saveDark(!dark);
                            session.shell.buildShell();
                            if ("history".equals(modelState.page)) session.history.showHistory();
                            else if ("connect".equals(modelState.page)) session.connection.showConnect(null);
                            else if ("sites".equals(modelState.page)) session.lifecycle.showSites();
                            else session.chat.showChat();
                        }));
        dialog.setOnShowListener(
                ignored -> {
                    dialog.getWindow().setBackgroundDrawable(new ColorDrawable(session.widgets.bg));
                    dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setTextColor(session.widgets.muted);
                });
        dialog.show();
    }

    void updateNavigation() {
        if (session.shell.headerTitle == null) return;
        boolean chat = "chat".equals(modelState.page);
        session.shell.headerTitle.setText(
                chat
                        ? activity.getString(R.string.main_naadan_ai)
                        : "history".equals(modelState.page)
                                ? activity.getString(R.string.main_chat_history)
                                : "sites".equals(modelState.page)
                                        ? activity.getString(R.string.main_sites)
                                        : activity.getString(R.string.main_connect_laptop));
        session.shell.backButton.setVisibility(chat ? View.GONE : View.VISIBLE);
        session.shell.brandLogo.setVisibility(chat ? View.VISIBLE : View.GONE);
    }
}
