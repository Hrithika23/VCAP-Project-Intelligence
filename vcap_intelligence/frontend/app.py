
import streamlit as st
import requests
from datetime import date
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
# --------------------------------------------------
# PAGE CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="VCAP Project Intelligence",
    page_icon="📊",
    layout="wide"
)

# --------------------------------------------------
# PRIVATE ZULIP REVIEW LINK
# --------------------------------------------------

incoming_token = st.query_params.get("review_token")

if incoming_token:
    st.session_state["review_token"] = incoming_token
    st.query_params.clear()


st.title("VCAP Project Intelligence")
st.caption("Zulip-powered Project Intelligence and Management")

# --------------------------------------------------
# BACKEND CONNECTION
# --------------------------------------------------

API = st.sidebar.text_input(
    "Backend API URL",
    value="https://glutinous-thread-conclude.ngrok-free.dev"
).rstrip("/")


def call(method, path, **kwargs):
    """Call the FastAPI backend."""

    try:
        response = requests.request(
            method,
            f"{API}{path}",
            timeout=120,
            **kwargs
        )

        if not response.ok:
            try:
                error_detail = response.json()
            except Exception:
                error_detail = response.text

            st.error(
                f"API Error ({response.status_code}): "
                f"{error_detail}"
            )
            return None

        if response.status_code == 204:
            return {}

        if response.content:
            return response.json()

        return {}

    except requests.exceptions.ConnectionError:
        st.error(
            "Cannot connect to the backend. "
            "Please make sure FastAPI is running."
        )
        return None

    except requests.exceptions.Timeout:
        st.error(
            "The backend request timed out. Please try again."
        )
        return None

    except Exception as e:
        st.error(f"Unexpected error: {e}")
        return None


def generate_mom_pdf(mom_text, project_name, report_date):

    buffer = BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=50,
        leftMargin=50,
        topMargin=50,
        bottomMargin=50
    )

    styles = getSampleStyleSheet()

    title_style = styles["Title"]
    heading_style = styles["Heading2"]
    body_style = ParagraphStyle(
        "MoMBody",
        parent=styles["BodyText"],
        fontSize=10,
        leading=15,
        spaceAfter=8
    )

    story = []

    story.append(Paragraph("MINUTES OF THE MEETING", title_style))
    story.append(Spacer(1, 20))

    story.append(Paragraph(
        f"<b>Project:</b> {escape(str(project_name))}",
        body_style
    ))

    story.append(Paragraph(
        f"<b>Meeting Date:</b> {escape(str(report_date))}",
        body_style
    ))

    story.append(Spacer(1, 20))

    for line in mom_text.splitlines():

        line = line.strip()

        if not line:
            story.append(Spacer(1, 8))

        elif line.startswith("## "):
            story.append(
                Paragraph(escape(line[3:]), heading_style)
            )

        elif line.startswith("# "):
            story.append(
                Paragraph(escape(line[2:]), heading_style)
            )

        elif line.startswith("- ") or line.startswith("* "):
            story.append(
                Paragraph("&#8226; " + escape(line[2:]), body_style)
            )

        else:
            story.append(
                Paragraph(escape(line), body_style)
            )

    doc.build(story)

    buffer.seek(0)

    return buffer.getvalue()


def get_projects():
    return call("GET", "/api/projects") or []


def project_selector(key="project_selector"):
    """Display a reusable project selector."""

    projects = get_projects()

    if not projects:
        st.info("No projects found. Create a project first.")
        return None

    selected = st.selectbox(
        "Select Project",
        projects,
        format_func=lambda p: (
            f'{p["name"]} | {p["industry"].title()}'
        ),
        key=key
    )

    return selected


# --------------------------------------------------
# SIDEBAR NAVIGATION
# --------------------------------------------------

if st.session_state.get("review_token"):

    page = "Verification Centre"
    st.sidebar.success("Private review link opened.")

else:

    page = st.sidebar.radio(
        "Navigation",
        [
            "Dashboard",
            "Settings",
            "Projects",
            "Conversation Sync",
            "AI Analysis",
            "Verification Centre",
            "Project Workspace"
        ]
    )

st.sidebar.divider()
st.sidebar.caption("VCAP Project Intelligence")


# ==================================================
# 1. SETTINGS
# ==================================================

if page == "Settings":

    st.header("Application Settings")

    st.write(
        "Configure your Zulip and Gemini connections. "
        "Verification notifications are sent through "
        "Zulip private messages."
    )

    with st.form("settings_form"):

        st.subheader("Zulip Configuration")

        zulip_site = st.text_input(
            "Zulip Site URL",
            placeholder="https://your-org.zulipchat.com"
        )

        zulip_email = st.text_input(
            "Zulip Bot Email"
        )

        zulip_api_key = st.text_input(
            "Zulip API Key",
            type="password"
        )

        st.divider()

        st.subheader("Gemini Configuration")

        gemini_api_key = st.text_input(
            "Gemini API Key",
            type="password"
        )

        submitted = st.form_submit_button(
            "Save Settings",
            use_container_width=True
        )

        if submitted:

            payload = {}

            if zulip_site.strip():
                payload["zulip_site"] = zulip_site.strip()

            if zulip_email.strip():
                payload["zulip_email"] = zulip_email.strip()

            if zulip_api_key.strip():
                payload["zulip_api_key"] = zulip_api_key.strip()

            if gemini_api_key.strip():
                payload["gemini_api_key"] = gemini_api_key.strip()

            if not payload:

                st.warning(
                    "Enter at least one setting before saving."
                )

            else:

                result = call(
                    "POST",
                    "/api/settings",
                    json=payload
                )

                if result is not None:
                    st.success("Settings saved successfully.")

    st.divider()

    st.subheader("Connection Tests")

    col1, col2 = st.columns(2)

    with col1:

        if st.button(
            "Test Backend",
            use_container_width=True
        ):

            result = call("GET", "/api/health")

            if result is not None:
                st.success("Backend is connected.")
                st.json(result)

    with col2:

        if st.button(
            "Test Zulip",
            use_container_width=True
        ):

            result = call("GET", "/api/zulip/streams")

            if result is not None:
                st.success(
                    f"Zulip connected. {len(result)} streams found."
                )


# ==================================================
# 2. PROJECTS
# ==================================================

elif page == "Projects":

    st.header("Project Management")

    st.subheader("Discover Zulip Streams and Topics")

    streams = call("GET", "/api/zulip/streams") or []

    if streams:

        stream = st.selectbox(
            "Select Zulip Stream",
            streams,
            format_func=lambda x: (
                f'{x.get("name")} (ID: {x.get("stream_id")})'
            ),
            key="project_stream"
        )

        topics = call(
            "GET",
            f'/api/zulip/streams/{stream["stream_id"]}/topics'
        ) or []

        if topics:

            topic = st.selectbox(
                "Select Topic",
                topics,
                format_func=lambda x: x.get("name", ""),
                key="project_topic"
            )

            st.divider()

            st.subheader("Create New Project")

            with st.form("create_project_form"):

                project_name = st.text_input(
                    "Project Name"
                )

                industry = st.selectbox(
                    "Project Industry",
                    [
                        "software",
                        "construction",
                        "manufacturing"
                    ]
                )

                create = st.form_submit_button(
                    "Create Project",
                    use_container_width=True
                )

                if create:

                    if not project_name.strip():

                        st.warning("Enter a project name.")

                    else:

                        payload = {
                            "name": project_name.strip(),
                            "industry": industry,
                            "stream_id": stream["stream_id"],
                            "stream_name": stream["name"],
                            "topic_name": topic["name"]
                        }

                        result = call(
                            "POST",
                            "/api/projects",
                            json=payload
                        )

                        if result:
                            st.success(
                                f'Project "{result["name"]}" created.'
                            )

        else:

            st.warning("No topics found in this stream.")

    else:

        st.info(
            "No Zulip streams found. Check your Zulip credentials "
            "in Settings."
        )

    st.divider()

    st.subheader("Registered Projects")

    projects = get_projects()

    if projects:

        st.dataframe(
            projects,
            use_container_width=True,
            hide_index=True
        )

    else:

        st.info("No projects have been created yet.")


# ==================================================
# 3. CONVERSATION SYNC
# ==================================================

elif page == "Conversation Sync":

    st.header("Zulip Conversation Synchronization")

    st.subheader("Which project are you synchronizing?")

    projects = get_projects()

    if not projects:

        st.warning(
            "No projects available. Please create a project first."
        )

    else:

        selected_project = st.selectbox(
            "Select Project",
            projects,
            format_func=lambda p: p["name"],
            key="sync_project_selection",
            placeholder="Choose a project"
        )

        if selected_project:

            st.divider()

            st.subheader("Selected Project Details")

            col1, col2 = st.columns(2)

            with col1:

                st.write(
                    f'**Project:** {selected_project["name"]}'
                )

                st.write(
                    f'**Industry:** {selected_project["industry"]}'
                )

            with col2:

                st.write(
                    f'**Zulip Stream:** '
                    f'{selected_project["stream_name"]}'
                )

                st.write(
                    f'**Topic:** {selected_project["topic_name"]}'
                )

            st.info(
                "Messages will be synchronized only into the "
                "selected project's database tables."
            )

            st.divider()

            confirm_sync = st.checkbox(
                f'I confirm that I want to synchronize '
                f'"{selected_project["name"]}"',
                key="confirm_sync_project"
            )

            if st.button(
                "Sync New Messages",
                use_container_width=True,
                disabled=not confirm_sync
            ):

                with st.spinner(
                    f'Synchronizing {selected_project["name"]}...'
                ):

                    result = call(
                        "POST",
                        f'/api/projects/{selected_project["id"]}/sync',
                        json={}
                    )

                if result:

                    st.success(
                        f'Synchronization completed for '
                        f'{selected_project["name"]}.'
                    )

                    col1, col2, col3 = st.columns(3)

                    col1.metric(
                        "New Messages",
                        result.get("inserted", 0)
                    )

                    col2.metric(
                        "Messages Fetched",
                        result.get("fetched", 0)
                    )

                    col3.metric(
                        "Duplicates Skipped",
                        result.get("duplicates_skipped", 0)
                    )


# ==================================================
# 4. AI ANALYSIS
# ==================================================

elif page == "AI Analysis":

    st.header("Gemini Message Analysis")

    project = project_selector("analysis_project")

    if project:

        st.write(
            f'Analyzing messages for: **{project["name"]}**'
        )

        st.write(
            f'Project Industry: **{project["industry"].title()}**'
        )

        limit = st.number_input(
            "Maximum Messages to Analyze",
            min_value=1,
            max_value=1000,
            value=100,
            step=10
        )

        if st.button(
            "Analyze Unprocessed Messages",
            use_container_width=True
        ):

            with st.spinner("Gemini is analyzing messages..."):

                result = call(
                    "POST",
                    f'/api/projects/{project["id"]}/analyze',
                    json={"limit": int(limit)}
                )

            if result:

                st.success("Analysis completed.")

                col1, col2 = st.columns(2)

                col1.metric(
                    "Messages Analyzed",
                    result.get("messages_analyzed", 0)
                )

                col2.metric(
                    "Review Items Created",
                    result.get("review_items_created", 0)
                )

        st.divider()

        st.subheader("Extracted Project Records")

        records = call(
            "GET",
            f'/api/projects/{project["id"]}/records'
        )

        if records:

            st.dataframe(
                records,
                use_container_width=True,
                hide_index=True
            )

        else:

            st.info("No analyzed records available yet.")


# ==================================================
# 5. VERIFICATION CENTRE
# ==================================================

elif page == "Verification Centre":

    st.header("Verification Centre")

    review_token = st.session_state.get("review_token")

    # --------------------------------------------------
    # A. PRIVATE REVIEW LINK
    # --------------------------------------------------

    if review_token:

        st.write(
            "Review the original Zulip message and Gemini's "
            "extracted information."
        )

        with st.spinner("Validating your private review link..."):

            review = call(
                "POST",
                "/api/reviews/token-details",
                json={"token": review_token}
            )

        if review:

            st.success("Private review link validated.")

            st.subheader(
                review.get("project_name", "Project Review")
            )

            st.caption(
                f'Review ID: {review.get("review_id", "N/A")} | '
                f'Zulip Message ID: '
                f'{review.get("zulip_message_id", "N/A")}'
            )

            st.divider()

            st.subheader("Original Zulip Message")

            st.info(
                review.get("original_message")
                or "Original message content is unavailable."
            )

            st.subheader("Gemini Analysis")

            st.write(
                f'**Entity:** {review.get("entity") or "Not available"}'
            )

            st.write(
                f'**Extracted Content:** '
                f'{review.get("extracted_content") or "Not available"}'
            )

            st.write(
                f'**Confidence:** '
                f'{review.get("confidence") or "Not available"}'
            )

            if review.get("expires_at"):
                st.caption(
                    f'Link expiry: {review["expires_at"]}'
                )

            st.divider()

            st.subheader("Your Verification")

            action = st.radio(
                "Select your action",
                ["Confirm", "Edit", "Delete"],
                horizontal=True,
                key="private_review_action"
            )

            edited_text = ""

            if action == "Edit":

                edited_text = st.text_area(
                    "Corrected Content",
                    value=review.get("extracted_content") or "",
                    key="private_review_edited_text"
                )

            note = st.text_area(
                "Additional Note (optional)",
                key="private_review_note"
            )

            if st.button(
                "Submit Verification",
                use_container_width=True,
                type="primary"
            ):

                if action == "Edit" and not edited_text.strip():

                    st.warning(
                        "Enter corrected content before submitting an Edit."
                    )

                else:

                    payload = {
                        "token": review_token,
                        "action": action,
                        "note": note,
                        "edited_text": (
                            edited_text if action == "Edit" else None
                        )
                    }

                    with st.spinner("Submitting your verification..."):

                        result = call(
                            "POST",
                            "/api/reviews/token-action",
                            json=payload
                        )

                    if result:

                        st.success(
                            result.get(
                                "message",
                                f'Your review was submitted: '
                                f'{result.get("status", action)}'
                            )
                        )

                        st.session_state.pop("review_token", None)

                        st.session_state.pop(
                            "private_review_action", None
                        )

                        st.session_state.pop(
                            "private_review_edited_text", None
                        )

                        st.session_state.pop(
                            "private_review_note", None
                        )

                        st.rerun()

        else:

            st.error(
                "This review link is invalid, expired, or has already "
                "been used. Please contact the project administrator "
                "if you need a new link."
            )

            if st.button("Close Verification"):

                st.session_state.pop("review_token", None)

                st.session_state.pop(
                    "private_review_action", None
                )

                st.session_state.pop(
                    "private_review_edited_text", None
                )

                st.session_state.pop(
                    "private_review_note", None
                )

                st.rerun()

    # --------------------------------------------------
    # B. ADMINISTRATOR REVIEW MANAGEMENT
    # --------------------------------------------------

    else:

        st.subheader("Review Message Management")

        st.info(
            "Administrators can view review messages and resend "
            "fresh private Zulip review links."
        )

        admin_key = st.text_input(
            "Review Administrator Key",
            type="password",
            key="review_admin_key"
        )

        st.divider()

        project = project_selector(
            "verification_admin_project"
        )

        if project:

            st.subheader(
                f'Reviews - {project["name"]}'
            )

            col_refresh, col_info = st.columns([1, 3])

            with col_refresh:

                if st.button(
                    "Refresh Reviews",
                    use_container_width=True
                ):
                    st.rerun()

            with col_info:

                st.caption(
                    "Review data is loaded from your FastAPI backend."
                )

            reviews = call(
                "GET",
                f'/api/reviews?project_id={project["id"]}'
            )

            if reviews is None:

                st.warning(
                    "Unable to load review messages. "
                    "Check the backend connection."
                )

            elif not isinstance(reviews, list):

                st.error(
                    "Unexpected review API response. "
                    "The backend should return a list of review items."
                )

                st.json(reviews)

            elif not reviews:

                st.info(
                    "No review messages found for this project."
                )

            else:

                def review_status(item):
                    return item.get(
                        "review_status",
                        item.get("status", "")
                    )

                pending_reviews = [
                    item for item in reviews
                    if review_status(item) == "Pending"
                ]

                waiting_reviews = [
                    item for item in reviews
                    if review_status(item) == "Waiting"
                ]

                confirmed_reviews = [
                    item for item in reviews
                    if review_status(item) == "Confirmed"
                ]

                col1, col2, col3 = st.columns(3)

                col1.metric(
                    "Pending Reviews",
                    len(pending_reviews)
                )

                col2.metric(
                    "Waiting Reviews",
                    len(waiting_reviews)
                )

                col3.metric(
                    "Confirmed Reviews",
                    len(confirmed_reviews)
                )

                st.divider()

                # ------------------------------------------
                # PENDING REVIEWS
                # ------------------------------------------

                st.subheader("Pending Review Messages")

                st.caption(
                    "Resending generates a new secure token with a "
                    "48-hour expiry and sends it to the original "
                    "Zulip sender."
                )

                if pending_reviews:

                    for item in pending_reviews:

                        item_id = item.get(
                            "id",
                            item.get("review_item_id")
                        )

                        review_id = item.get("review_id", "N/A")

                        sender_id = item.get(
                            "original_sender_id",
                            "N/A"
                        )

                        message_id = item.get(
                            "zulip_message_id",
                            "N/A"
                        )

                        expiry = item.get(
                            "token_expires_at",
                            item.get("expires_at", "N/A")
                        )

                        with st.expander(
                            f"Review Item #{item_id} | "
                            f"Review #{review_id}"
                        ):

                            st.write(
                                f"**Review Item ID:** {item_id}"
                            )

                            st.write(
                                f"**Review ID:** {review_id}"
                            )

                            st.write(
                                f"**Original Sender ID:** {sender_id}"
                            )

                            st.write(
                                f"**Zulip Message ID:** {message_id}"
                            )

                            st.write(
                                f"**Token Expiry:** {expiry}"
                            )

                            st.write(
                                f"**Status:** {review_status(item)}"
                            )

                            if not admin_key.strip():

                                st.warning(
                                    "Enter the administrator key above "
                                    "to enable resending."
                                )

                            elif item_id is None:

                                st.error(
                                    "The backend response does not "
                                    "contain the review item ID."
                                )

                            else:

                                if st.button(
                                    f"Resend Review Link - Item {item_id}",
                                    key=f"resend_review_{item_id}",
                                    use_container_width=True
                                ):

                                    with st.spinner(
                                        "Generating a fresh review token "
                                        "and sending Zulip DM..."
                                    ):

                                        result = call(
                                            "POST",
                                            f"/api/reviews/{item_id}/resend",
                                            headers={
                                                "X-Review-Admin-Key": (
                                                    admin_key.strip()
                                                )
                                            }
                                        )

                                    if result is not None:

                                        st.success(
                                            result.get(
                                                "message",
                                                "Review link resend request "
                                                "completed."
                                            )
                                        )

                                        st.rerun()

                else:

                    st.success(
                        "There are no Pending review messages."
                    )

                # ------------------------------------------
                # WAITING REVIEWS
                # ------------------------------------------

                if waiting_reviews:

                    st.divider()

                    st.subheader("Waiting Review Messages")

                    st.info(
                        "These review messages are waiting for an "
                        "earlier review to be completed. They should "
                        "be activated automatically by the backend "
                        "when the earlier review is resolved."
                    )

                    for item in waiting_reviews:

                        st.write(
                            f'**Review Item:** '
                            f'{item.get("id", "N/A")} | '
                            f'**Review ID:** '
                            f'{item.get("review_id", "N/A")} | '
                            f'**Sender ID:** '
                            f'{item.get("original_sender_id", "N/A")}'
                        )

                # ------------------------------------------
                # ALL REVIEW MESSAGES
                # ------------------------------------------

                st.divider()

                st.subheader("All Review Messages")

                display_reviews = []

                for item in reviews:

                    display_reviews.append({
                        "Item ID": item.get(
                            "id",
                            item.get("review_item_id")
                        ),
                        "Review ID": item.get("review_id"),
                        "Sender ID": item.get(
                            "original_sender_id"
                        ),
                        "Zulip Message ID": item.get(
                            "zulip_message_id"
                        ),
                        "Status": review_status(item),
                        "Expiry": item.get(
                            "token_expires_at",
                            item.get("expires_at")
                        )
                    })

                st.dataframe(
                    display_reviews,
                    use_container_width=True,
                    hide_index=True
                )


# ==================================================
# 6. PROJECT WORKSPACE
#    PROJECT CHAT + MOM IN ONE PAGE
# ==================================================

elif page == "Project Workspace":

    st.header("Project Workspace")

    st.write(
        "Use Project Chat to ask questions about the project, "
        "or generate Minutes of Meeting for a selected date."
    )

    project = project_selector("workspace_project")

    if project:

        st.divider()

        st.subheader(project["name"])

        st.caption(
            f'Industry: {project["industry"].title()} | '
            f'Stream: {project["stream_name"]} | '
            f'Topic: {project["topic_name"]}'
        )

        chat_tab, mom_tab = st.tabs(
            [
                "💬 Project AI Chat",
                "📄 MoM & Reports"
            ]
        )

        # ------------------------------------------
        # PROJECT AI CHAT
        # ------------------------------------------

        with chat_tab:

            st.subheader("Ask Questions About Your Project")

            st.write(
                "Ask Gemini about project progress, completed work, "
                "pending tasks, commitments, blockers, risks, "
                "and other extracted project information."
            )

            question = st.text_area(
                "Enter your question",
                placeholder=(
                    "Example: What is the current project status? "
                    "What are the pending tasks?"
                ),
                height=100,
                key="workspace_chat_question"
            )

            if st.button(
                "Ask VCAP",
                use_container_width=True,
                key="workspace_ask_button"
            ):

                if not question.strip():

                    st.warning("Enter a question first.")

                else:

                    with st.spinner(
                        "VCAP is searching project information..."
                    ):

                        result = call(
                            "POST",
                            f'/api/projects/{project["id"]}/chat',
                            json={"question": question.strip()}
                        )

                    if result:

                        history_key = (
                            f'chat_history_{project["id"]}'
                        )

                        st.session_state[history_key] = (
                            st.session_state.get(history_key, [])
                        )

                        st.session_state[history_key].append({
                            "question": question.strip(),
                            "answer": result.get(
                                "answer",
                                "No answer returned."
                            )
                        })

            history_key = f'chat_history_{project["id"]}'

            if st.session_state.get(history_key):

                st.divider()

                st.subheader("Conversation History")

                for item in reversed(
                    st.session_state[history_key]
                ):

                    with st.chat_message("user"):
                        st.write(item["question"])

                    with st.chat_message("assistant"):
                        st.markdown(item["answer"])

                if st.button(
                    "Clear Chat History",
                    key="clear_chat_history"
                ):

                    st.session_state[history_key] = []
                    st.rerun()

        # ------------------------------------------
        # MOM AND REPORTS
        # ------------------------------------------

        with mom_tab:

            st.subheader("Minutes of Meeting")

            st.write(
                "Generate meeting minutes using the messages "
                "imported from the selected project's Zulip topic."
            )

            report_date = st.date_input(
                "Select Meeting Date",
                value=date.today(),
                key="workspace_mom_date"
            )

            if st.button(
                "Generate MoM",
                use_container_width=True,
                key="workspace_generate_mom"
            ):

                with st.spinner(
                    "Generating Minutes of Meeting..."
                ):

                    result = call(
                        "POST",
                        f'/api/projects/{project["id"]}/mom',
                        params={
                            "report_date": str(report_date)
                        }
                    )

                if result:

                    st.success("Minutes of Meeting generated.")

                    st.markdown("---")

                    st.subheader(
                        f'MoM - {result.get("date", report_date)}'
                    )

                    st.markdown(
                        result.get(
                            "mom",
                            "No MoM content returned."
                        )
                    )

                    st.caption(
                        "Source messages: "
                        f'{result.get("source_message_count", 0)}'
                    )

                    
                    mom_text = result.get("mom", "")

                    pdf_data = generate_mom_pdf(
                        mom_text,
                        project["name"],
                        report_date
                    )

                    st.download_button(
                        label="Download MoM as PDF",
                        data=pdf_data,
                        file_name=(
                            f'MoM_{project["name"].replace(" ", "_")}_'
                            f'{report_date}.pdf'
                        ),
                        mime="application/pdf",
                        use_container_width=True
                    )
                    # st.download_button(
                    #     label="Download MoM",
                    #     data=result.get("mom", ""),
                    #     file_name=(
                    #         f'MoM_{project["name"].replace(" ", "_")}_'
                    #         f'{report_date}.txt'
                    #     ),
                    #     mime="text/plain",
                    #     use_container_width=True
                    # )

            st.divider()

            st.subheader("Report Information")

            st.info(
                "The current backend provides MoM generation. "
                "A saved-report history and EOD report feature "
                "will need their own backend API endpoints "
                "before they can be displayed here."
            )


# ==================================================
# 7. PROJECT DASHBOARD
# ==================================================

elif page == "Dashboard":

    st.header("Project Dashboard")

    project = project_selector("dashboard_project")

    if project:

        records = call(
            "GET",
            f'/api/projects/{project["id"]}/records'
        ) or []

        reviews = call(
            "GET",
            f'/api/reviews?project_id={project["id"]}'
        ) or []

        pending_reviews = [
            item for item in reviews
            if item.get(
                "review_status",
                item.get("status", "")
            ) == "Pending"
        ]

        confirmed_reviews = [
            item for item in reviews
            if item.get(
                "review_status",
                item.get("status", "")
            ) == "Confirmed"
        ]

        col1, col2, col3, col4 = st.columns(4)

        col1.metric(
            "Analyzed Records",
            len(records)
        )

        col2.metric(
            "Pending Reviews",
            len(pending_reviews)
        )

        col3.metric(
            "Confirmed Reviews",
            len(confirmed_reviews)
        )

        col4.metric(
            "Project Industry",
            project["industry"].title()
        )

        st.divider()

        st.subheader("Project Information")

        info1, info2 = st.columns(2)

        with info1:

            st.write(f'**Project:** {project["name"]}')
            st.write(f'**Stream:** {project["stream_name"]}')

        with info2:

            st.write(f'**Topic:** {project["topic_name"]}')
            st.write(f'**Industry:** {project["industry"].title()}')

        st.divider()

        st.subheader("Latest Project Records")

        if records:

            st.dataframe(
                records,
                use_container_width=True,
                hide_index=True
            )

        else:

            st.info(
                "No analyzed records available. "
                "Synchronize conversations and run AI Analysis first."
            )

    else:

        st.info(
            "Create your first project to view the dashboard."
        )
