from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory
from config import get_db_connection
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from uuid import uuid4
from difflib import SequenceMatcher
import os

app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY", "development-key-change-this")

# IMAGE UPLOAD SETTINGS

UPLOAD_FOLDER = os.path.join("uploads", "items")
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png"}
MAX_IMAGE_SIZE = 5 * 1024 * 1024

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = MAX_IMAGE_SIZE

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def save_item_image(file):

    if not file or file.filename == "":
        return None

    if not allowed_file(file.filename):
        raise ValueError("Only JPG, JPEG and PNG images are allowed.")

    extension = file.filename.rsplit(".", 1)[1].lower()
    filename = secure_filename(f"{uuid4().hex}.{extension}")

    file.save(os.path.join(UPLOAD_FOLDER, filename))

    return f"uploads/items/{filename}"


# SMART ITEM MATCHING FUNCTION

def calculate_similarity(text1, text2):

    text1 = str(text1).lower().strip()
    text2 = str(text2).lower().strip()

    if not text1 or not text2:
        return 0

    similarity = SequenceMatcher(
        None,
        text1,
        text2
    ).ratio()

    return round(similarity * 100, 2)


# DISPLAY UPLOADED ITEM IMAGES

@app.route("/item-image/<filename>")
def item_image(filename):

    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        filename
    )


# HOME PAGE

@app.route("/")
def home():
    return render_template("index.html")


# DATABASE TEST

@app.route("/test-db")
def test_db():

    try:
        connection = get_db_connection()
        connection.close()

        return "Database connected successfully!"

    except Exception as error:
        return f"Database connection failed: {error}"


# REGISTER

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not all([full_name, email, phone, password, confirm_password]):
            flash("Please fill in all fields.")
            return redirect(url_for("register"))

        if password != confirm_password:
            flash("Passwords do not match.")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect(url_for("register"))

        password_hash = generate_password_hash(password)
        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:

                cursor.execute(
                    "SELECT id FROM users WHERE email = %s",
                    (email,)
                )

                existing_user = cursor.fetchone()

                if existing_user:
                    flash("This email is already registered.")
                    return redirect(url_for("register"))

                cursor.execute(
                    """
                    INSERT INTO users
                    (full_name, email, password_hash, phone, role)
                    VALUES (%s, %s, %s, %s, 'user')
                    """,
                    (full_name, email, password_hash, phone)
                )

            connection.commit()

            flash("Registration successful! Please login.")
            return redirect(url_for("login"))

        except Exception as error:
            connection.rollback()
            print("Registration error:", error)
            flash("Registration failed. Please try again.")

        finally:
            connection.close()

    return render_template("register.html")


# LOGIN

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:

                cursor.execute(
                    "SELECT * FROM users WHERE email = %s",
                    (email,)
                )

                user = cursor.fetchone()

            if user and check_password_hash(user["password_hash"], password):

                session.clear()
                session["user_id"] = user["id"]
                session["user_name"] = user["full_name"]

                flash("Login successful!")
                return redirect(url_for("home"))

            flash("Invalid email or password.")

        finally:
            connection.close()

    return render_template("login.html")


# REPORT LOST ITEM

@app.route("/report-lost", methods=["GET", "POST"])
def report_lost():

    if "user_id" not in session:
        flash("Please login before reporting a lost item.")
        return redirect(url_for("login"))

    if request.method == "POST":

        item_name = request.form.get("item_name", "").strip()
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        incident_date = request.form.get("incident_date", "").strip()

        image_file = request.files.get("image")
        image_path = None

        if not all([item_name, category, description, location, incident_date]):
            flash("Please complete all required fields.")
            return redirect(url_for("report_lost"))

        try:
            if image_file and image_file.filename:
                image_path = save_item_image(image_file)

        except ValueError as error:
            flash(str(error))
            return redirect(url_for("report_lost"))

        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:

                cursor.execute(
                    """
                    INSERT INTO items
                    (user_id, report_type, item_name, category,
                     description, location, incident_date, image_path)
                    VALUES (%s, 'lost', %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        session["user_id"],
                        item_name,
                        category,
                        description,
                        location,
                        incident_date,
                        image_path
                    )
                )

            connection.commit()

            flash("Lost item report submitted successfully!")
            return redirect(url_for("home"))

        except Exception as error:
            connection.rollback()
            print("Lost report error:", error)
            flash("Unable to submit your report. Please try again.")

        finally:
            connection.close()

    return render_template("report_lost.html")


# REPORT FOUND ITEM

@app.route("/report-found", methods=["GET", "POST"])
def report_found():

    if "user_id" not in session:
        flash("Please login before reporting a found item.")
        return redirect(url_for("login"))

    if request.method == "POST":

        item_name = request.form.get("item_name", "").strip()
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        incident_date = request.form.get("incident_date", "").strip()

        image_file = request.files.get("image")
        image_path = None

        if not all([item_name, category, description, location, incident_date]):
            flash("Please complete all required fields.")
            return redirect(url_for("report_found"))

        try:
            if image_file and image_file.filename:
                image_path = save_item_image(image_file)

        except ValueError as error:
            flash(str(error))
            return redirect(url_for("report_found"))

        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:

                cursor.execute(
                    """
                    INSERT INTO items
                    (user_id, report_type, item_name, category,
                     description, location, incident_date, image_path)
                    VALUES (%s, 'found', %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        session["user_id"],
                        item_name,
                        category,
                        description,
                        location,
                        incident_date,
                        image_path
                    )
                )

            connection.commit()

            flash("Found item report submitted successfully!")
            return redirect(url_for("home"))

        except Exception as error:
            connection.rollback()
            print("Found report error:", error)
            flash("Unable to submit your report. Please try again.")

        finally:
            connection.close()

    return render_template("report_found.html")


# VIEW, SEARCH AND FILTER ITEMS

@app.route("/items")
def view_items():

    if "user_id" not in session:
        flash("Please login to view reported items.")
        return redirect(url_for("login"))

    search_term = request.args.get("search", "").strip()
    report_type = request.args.get("report_type", "").strip().lower()

    if report_type not in ["", "lost", "found"]:
        report_type = ""

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            query = """
                SELECT *
                FROM items
                WHERE 1=1
            """

            params = []

            if search_term:

                query += """
                    AND (
                        item_name LIKE %s
                        OR category LIKE %s
                        OR description LIKE %s
                    )
                """

                search_value = f"%{search_term}%"

                params.extend([
                    search_value,
                    search_value,
                    search_value
                ])

            if report_type:
                query += " AND report_type = %s"
                params.append(report_type)

            query += " ORDER BY created_at DESC"

            cursor.execute(query, tuple(params))
            items = cursor.fetchall()

        return render_template("items.html", items=items)

    except Exception as error:
        print("View items error:", error)
        flash("Unable to load items. Please try again.")
        return redirect(url_for("home"))

    finally:
        connection.close()


# EDIT MY REPORT

@app.route("/edit-report/<int:item_id>", methods=["GET", "POST"])
def edit_report(item_id):

    if "user_id" not in session:
        flash("Please login first.")
        return redirect(url_for("login"))

    user_id = session["user_id"]
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT id, item_name, category, description,
                       location, incident_date
                FROM items
                WHERE id = %s AND user_id = %s
            """, (item_id, user_id))

            item = cursor.fetchone()

            if not item:
                flash("Report not found or you are not allowed to edit it.")
                return redirect(url_for("view_items"))

            if request.method == "POST":

                item_name = request.form.get("item_name", "").strip()
                category = request.form.get("category", "").strip()
                description = request.form.get("description", "").strip()
                location = request.form.get("location", "").strip()
                incident_date = request.form.get("incident_date", "").strip()

                if not all([
                    item_name, category, description,
                    location, incident_date
                ]):
                    flash("Please fill in all required fields.")
                    return render_template("edit_report.html", item=item)

                cursor.execute("""
                    UPDATE items
                    SET item_name = %s,
                        category = %s,
                        description = %s,
                        location = %s,
                        incident_date = %s
                    WHERE id = %s AND user_id = %s
                """, (
                    item_name, category, description,
                    location, incident_date, item_id, user_id
                ))

                connection.commit()

                flash("Your report was updated successfully!")
                return redirect(url_for("view_items"))

        return render_template("edit_report.html", item=item)

    except Exception as error:
        connection.rollback()
        print("Edit report error:", error)
        flash("Unable to update report. Please try again.")
        return redirect(url_for("view_items"))

    finally:
        connection.close()


# DELETE MY REPORT

@app.route("/delete-report/<int:item_id>", methods=["POST"])
def delete_report(item_id):

    if "user_id" not in session:
        flash("Please login to delete your report.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute(
                "DELETE FROM items WHERE id=%s AND user_id=%s",
                (item_id, session["user_id"])
            )

            if cursor.rowcount == 0:
                flash("Report not found or you are not allowed to delete it.")
            else:
                connection.commit()
                flash("Your report was deleted successfully!")

    except Exception as error:
        connection.rollback()
        print("Delete report error:", error)
        flash("Unable to delete this report. It may be linked to another record.")

    finally:
        connection.close()

    return redirect(url_for("view_items"))


# SMART ITEM MATCHING PAGE

@app.route("/matches")
def view_matches():

    if "user_id" not in session:
        flash("Please login to view possible matches.")
        return redirect(url_for("login"))

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT * FROM items
            WHERE report_type = 'lost'
            AND item_status = 'open'
        """)
        lost_items = cursor.fetchall()

        cursor.execute("""
            SELECT * FROM items
            WHERE report_type = 'found'
            AND item_status = 'open'
        """)
        found_items = cursor.fetchall()

        matches = []

        for lost in lost_items:
            for found in found_items:

                name_score = calculate_similarity(
                    lost["item_name"], found["item_name"]
                )

                category_score = calculate_similarity(
                    lost["category"], found["category"]
                )

                description_score = calculate_similarity(
                    lost["description"], found["description"]
                )

                location_score = calculate_similarity(
                    lost["location"], found["location"]
                )

                total_score = round(
                    (name_score * 0.40) +
                    (category_score * 0.25) +
                    (description_score * 0.20) +
                    (location_score * 0.15), 2
                )

                if total_score >= 60:

                    cursor.execute("""
                        INSERT IGNORE INTO item_matches
                        (lost_item_id, found_item_id,
                         similarity_score, match_status)
                        VALUES (%s, %s, %s, 'suggested')
                    """, (
                        lost["id"],
                        found["id"],
                        total_score
                    ))

                    cursor.execute("""
                        SELECT id, match_status
                        FROM item_matches
                        WHERE lost_item_id = %s
                        AND found_item_id = %s
                    """, (lost["id"], found["id"]))

                    saved_match = cursor.fetchone()

                    if saved_match:
                        matches.append({
                            "match_id": saved_match["id"],
                            "match_status": saved_match["match_status"],
                            "lost_name": lost["item_name"],
                            "lost_category": lost["category"],
                            "found_name": found["item_name"],
                            "found_category": found["category"],
                            "score": total_score
                        })

        conn.commit()

        matches.sort(
            key=lambda x: x["score"],
            reverse=True
        )

        return render_template("matches.html", matches=matches)

    except Exception as error:
        conn.rollback()
        print("Matching error:", error)
        flash("Unable to load possible matches.")
        return redirect(url_for("view_items"))

    finally:
        conn.close()


# CONFIRM OR REJECT MATCH

@app.route("/update-match/<int:match_id>/<action>", methods=["POST"])
def update_match_status(match_id, action):

    if "user_id" not in session:
        flash("Please login first.")
        return redirect(url_for("login"))

    if action not in ["confirm", "reject"]:
        flash("Invalid match action.")
        return redirect(url_for("view_matches"))

    new_status = "confirmed" if action == "confirm" else "rejected"

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT m.id, m.match_status
                FROM item_matches m
                INNER JOIN items lost
                    ON m.lost_item_id = lost.id
                INNER JOIN items found
                    ON m.found_item_id = found.id
                WHERE m.id = %s
                AND (
                    lost.user_id = %s
                    OR found.user_id = %s
                )
                FOR UPDATE
            """, (
                match_id,
                session["user_id"],
                session["user_id"]
            ))

            match = cursor.fetchone()

            if not match:
                flash("Match not found or you are not allowed to update it.")
                return redirect(url_for("view_matches"))

            if match["match_status"] != "suggested":
                flash("This match has already been reviewed.")
                return redirect(url_for("view_matches"))

            cursor.execute("""
                UPDATE item_matches
                SET match_status = %s
                WHERE id = %s
                AND match_status = 'suggested'
            """, (new_status, match_id))

            connection.commit()

            if new_status == "confirmed":
                flash("Match confirmed. Ownership verification is still required.")
            else:
                flash("Match suggestion rejected successfully.")

    except Exception as error:
        connection.rollback()
        print("Match update error:", error)
        flash("Unable to update match. Please try again.")

    finally:
        connection.close()

    return redirect(url_for("view_matches"))
# SUBMIT OWNERSHIP CLAIM

@app.route("/claim/<int:item_id>", methods=["GET", "POST"])
def submit_claim(item_id):

    if "user_id" not in session:
        flash("Please login to submit an ownership claim.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT id, item_name, category, report_type, item_status
                FROM items
                WHERE id = %s
                AND report_type = 'found'
            """, (item_id,))

            item = cursor.fetchone()

            if not item:
                flash("Found item not found.")
                return redirect(url_for("view_items"))

            if item["item_status"] != "open":
                flash("This item is not available for claims.")
                return redirect(url_for("view_items"))

            if request.method == "POST":

                claim_description = request.form.get(
                    "claim_description", ""
                ).strip()

                if len(claim_description) < 20:
                    flash("Please provide at least 20 characters of claim details.")
                    return render_template(
                        "claim_item.html",
                        item=item
                    )

                cursor.execute("""
                    INSERT INTO claims
                    (item_id, claimant_id, claim_description, claim_status)
                    VALUES (%s, %s, %s, 'pending')
                """, (
                    item_id,
                    session["user_id"],
                    claim_description
                ))

                connection.commit()

                flash("Your ownership claim was submitted successfully!")
                return redirect(url_for("view_items"))

        return render_template("claim_item.html", item=item)

    except Exception as error:
        connection.rollback()
        print("Claim submission error:", error)
        flash("Unable to submit your claim. Please try again.")
        return redirect(url_for("view_items"))

    finally:
        connection.close()
@app.route("/admin/claims")
def admin_claims():

    if "user_id" not in session:
        flash("Please login first.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # Check whether the logged-in user is an admin
            cursor.execute(
                "SELECT role FROM users WHERE id = %s",
                (session["user_id"],)
            )
            current_user = cursor.fetchone()

            if not current_user or current_user["role"] != "admin":
                flash("Access denied. Admin permission required.")
                return redirect(url_for("index"))

            # Get all ownership claims
            cursor.execute("""
                SELECT
                    c.id AS claim_id,
                    c.claim_description,
                    c.claim_status,
                    c.created_at,
                    i.item_name,
                    i.category,
                    u.full_name AS claimant_name
                FROM claims c
                JOIN items i ON c.item_id = i.id
                JOIN users u ON c.claimant_id = u.id
                ORDER BY c.created_at DESC
            """)

            claims = cursor.fetchall()

        return render_template("admin_claims.html", claims=claims)

    except Exception as error:
        print("Admin claims error:", error)
        flash("Unable to load ownership claims.")
        return redirect(url_for("index"))

    finally:
        connection.close()

@app.route("/admin/review-claim/<int:claim_id>/<action>", methods=["POST"])
def review_claim(claim_id, action):

    if "user_id" not in session:
        flash("Please login first.")
        return redirect(url_for("login"))

    if action not in ["approve", "reject"]:
        flash("Invalid review action.")
        return redirect(url_for("admin_claims"))

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # Verify admin permission
            cursor.execute(
                "SELECT role FROM users WHERE id = %s",
                (session["user_id"],)
            )

            current_user = cursor.fetchone()

            if not current_user or current_user["role"] != "admin":
                flash("Access denied. Admin permission required.")
                return redirect(url_for("home"))

            new_status = "approved" if action == "approve" else "rejected"

            # Update pending claim
            cursor.execute("""
                UPDATE claims
                SET claim_status = %s
                WHERE id = %s
                AND claim_status = 'pending'
            """, (new_status, claim_id))

            if cursor.rowcount == 0:
                connection.rollback()
                flash("Claim not found or already reviewed.")

            else:

                # Get claimant and item details
                cursor.execute("""
                    SELECT c.claimant_id, i.item_name
                    FROM claims c
                    JOIN items i ON c.item_id = i.id
                    WHERE c.id = %s
                """, (claim_id,))

                claim_info = cursor.fetchone()

                if claim_info:

                    message = (
                        "Your ownership claim for "
                        + claim_info["item_name"]
                        + " has been "
                        + new_status
                        + " by the admin."
                    )

                    # Save notification
                    cursor.execute("""
                        INSERT INTO notifications
                        (user_id, message, is_read)
                        VALUES (%s, %s, 0)
                    """, (claim_info["claimant_id"], message))

                connection.commit()

                flash(
                    "Ownership claim "
                    + new_status
                    + " successfully!"
                )

    except Exception as error:
        connection.rollback()
        print("Claim review error:", error)
        flash("Unable to review this claim.")

    finally:
        connection.close()

    return redirect(url_for("admin_claims"))
 # USER NOTIFICATIONS

@app.route("/notifications")
def view_notifications():

    if "user_id" not in session:
        flash("Please login to view your notifications.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT id, message, is_read, created_at
                FROM notifications
                WHERE user_id = %s
                ORDER BY created_at DESC
            """, (session["user_id"],))

            notifications = cursor.fetchall()

        return render_template(
            "notifications.html",
            notifications=notifications
        )

    except Exception as error:
        print("Notifications error:", error)
        flash("Unable to load notifications.")
        return redirect(url_for("home"))

    finally:
        connection.close()   
# MARK NOTIFICATION AS READ

@app.route("/mark-notification-read/<int:notification_id>", methods=["POST"])
def mark_notification_read(notification_id):

    if "user_id" not in session:
        flash("Please login first.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                UPDATE notifications
                SET is_read = 1
                WHERE id = %s
                AND user_id = %s
            """, (notification_id, session["user_id"]))

            if cursor.rowcount > 0:
                connection.commit()
                flash("Notification marked as read!")
            else:
                connection.rollback()
                flash("Notification not found.")

    except Exception as error:
        connection.rollback()
        print("Mark notification error:", error)
        flash("Unable to update notification.")

    finally:
        connection.close()

    return redirect(url_for("view_notifications"))        
# USER DASHBOARD

@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        flash("Please login to view your dashboard.")
        return redirect(url_for("login"))

    user_id = session["user_id"]
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT COUNT(*) AS total_reports
                FROM items
                WHERE user_id = %s
            """, (user_id,))
            total_reports = cursor.fetchone()["total_reports"]

            cursor.execute("""
                SELECT COUNT(*) AS lost_items
                FROM items
                WHERE user_id = %s AND report_type = 'lost'
            """, (user_id,))
            lost_items = cursor.fetchone()["lost_items"]

            cursor.execute("""
                SELECT COUNT(*) AS found_items
                FROM items
                WHERE user_id = %s AND report_type = 'found'
            """, (user_id,))
            found_items = cursor.fetchone()["found_items"]

            cursor.execute("""
                SELECT COUNT(*) AS matched_items
                FROM items
                WHERE user_id = %s AND item_status = 'matched'
            """, (user_id,))
            matched_items = cursor.fetchone()["matched_items"]

        return render_template(
            "dashboard.html",
            total_reports=total_reports,
            lost_items=lost_items,
            found_items=found_items,
            matched_items=matched_items
        )

    except Exception as error:
        print("Dashboard error:", error)
        flash("Unable to load dashboard. Please try again.")
        return redirect(url_for("home"))

    finally:
        connection.close()


# LOGOUT

@app.route("/logout")
def logout():

    session.clear()
    flash("You have logged out successfully.")

    return redirect(url_for("home"))



@app.route("/admin/dashboard")
def admin_dashboard():

    if "user_id" not in session:
        flash("Please login first.")
        return redirect(url_for("login"))

    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute(
        "SELECT role FROM users WHERE id = %s",
        (session["user_id"],)
    )
    user = cursor.fetchone()

    if not user or user["role"] != "admin":
        cursor.close()
        connection.close()
        flash("Access denied. Admin only.")
        return redirect(url_for("index"))

    cursor.execute("SELECT COUNT(*) AS total FROM users")
    total_users = cursor.fetchone()["total"]

    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM items
        WHERE report_type = 'lost'
    """)
    total_lost = cursor.fetchone()["total"]

    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM items
        WHERE report_type = 'found'
    """)
    total_found = cursor.fetchone()["total"]

    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM claims
        WHERE claim_status = 'pending'
    """)
    pending_claims = cursor.fetchone()["total"]

    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM claims
        WHERE claim_status = 'approved'
    """)
    approved_claims = cursor.fetchone()["total"]

    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM claims
        WHERE claim_status = 'rejected'
    """)
    rejected_claims = cursor.fetchone()["total"]

    cursor.close()
    connection.close()

    return render_template(
        "admin_dashboard.html",
        total_users=total_users,
        total_lost=total_lost,
        total_found=total_found,
        pending_claims=pending_claims,
        approved_claims=approved_claims,
        rejected_claims=rejected_claims
    )  
# ADMIN USER MANAGEMENT

@app.route("/admin/users")
def admin_users():

    if "user_id" not in session:
        flash("Please login first.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute(
                "SELECT role FROM users WHERE id = %s",
                (session["user_id"],)
            )
            current_user = cursor.fetchone()

            if not current_user or current_user["role"] != "admin":
                flash("Access denied. Admin permission required.")
                return redirect(url_for("home"))

            cursor.execute("""
                SELECT id, full_name, email, phone, role, created_at
                FROM users
                ORDER BY created_at DESC
            """)

            users = cursor.fetchall()

        return render_template(
            "admin_users.html",
            users=users
        )

    except Exception as error:
        print("Admin users error:", error)
        flash("Unable to load registered users.")
        return redirect(url_for("home"))

    finally:
        connection.close()      
if __name__ == "__main__":
    app.run(debug=True)