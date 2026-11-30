class LecturerService:
    def __init__(self, database):
        self.database = database

    def list_lecturers(self):
        return self.database.query(
            """SELECT l.name, u.email, u.active, count(c.id) AS course_count
               FROM lecturers l JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER'
               LEFT JOIN courses c ON c.lecturer_id = l.id
               GROUP BY l.id
               ORDER BY u.active DESC, l.name COLLATE NOCASE, u.email COLLATE NOCASE, l.id"""
        )
