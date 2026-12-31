-- MySQL 8 schema, generated from models.py
CREATE DATABASE IF NOT EXISTS smartscan_cat CHARACTER SET utf8mb4;
USE smartscan_cat;

CREATE TABLE admin_users (
	username VARCHAR(50) NOT NULL, 
	full_name VARCHAR(100) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	`role` VARCHAR(20) NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (username)
);

CREATE TABLE departments (
	code VARCHAR(20) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);

CREATE TABLE subjects (
	code VARCHAR(20) NOT NULL, 
	title VARCHAR(150) NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);

CREATE TABLE examinations (
	cat_type VARCHAR(10) NOT NULL, 
	subject_id INTEGER NOT NULL, 
	department_id INTEGER NOT NULL, 
	semester SMALLINT NOT NULL, 
	exam_date DATE NOT NULL, 
	session VARCHAR(2) NOT NULL, 
	either_or BOOL NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_exam UNIQUE (cat_type, subject_id, department_id, semester, exam_date), 
	FOREIGN KEY(subject_id) REFERENCES subjects (id) ON DELETE RESTRICT, 
	FOREIGN KEY(department_id) REFERENCES departments (id) ON DELETE RESTRICT
);
CREATE INDEX ix_examinations_cat_type ON examinations (cat_type);
CREATE INDEX ix_examinations_semester ON examinations (semester);
CREATE INDEX ix_examinations_subject_id ON examinations (subject_id);

CREATE TABLE students (
	register_number VARCHAR(20) NOT NULL, 
	roll_number VARCHAR(20), 
	name VARCHAR(100) NOT NULL, 
	department_id INTEGER, 
	semester SMALLINT, 
	year SMALLINT, 
	section VARCHAR(10), 
	access_code_hash VARCHAR(255), 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (register_number), 
	UNIQUE (roll_number), 
	FOREIGN KEY(department_id) REFERENCES departments (id) ON DELETE RESTRICT
);
CREATE INDEX ix_students_department_id ON students (department_id);
CREATE INDEX ix_students_name ON students (name);
CREATE INDEX ix_students_semester ON students (semester);

CREATE TABLE answer_sheets (
	exam_id INTEGER NOT NULL, 
	student_id INTEGER, 
	original_path VARCHAR(255) NOT NULL, 
	page_image_path VARCHAR(255), 
	processed_path VARCHAR(255), 
	original_filename VARCHAR(255) NOT NULL, 
	source VARCHAR(10) NOT NULL, 
	page_count SMALLINT NOT NULL, 
	front_page SMALLINT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	engine VARCHAR(40), 
	extraction_json TEXT(16000000), 
	error_message TEXT, 
	uploaded_by INTEGER NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(exam_id) REFERENCES examinations (id) ON DELETE RESTRICT, 
	FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE RESTRICT, 
	FOREIGN KEY(uploaded_by) REFERENCES admin_users (id) ON DELETE RESTRICT
);
CREATE INDEX ix_answer_sheets_exam_id ON answer_sheets (exam_id);
CREATE INDEX ix_answer_sheets_status ON answer_sheets (status);
CREATE INDEX ix_answer_sheets_student_id ON answer_sheets (student_id);

CREATE TABLE exam_question_templates (
	exam_id INTEGER NOT NULL, 
	part VARCHAR(2) NOT NULL, 
	main_no SMALLINT NOT NULL, 
	sub_label VARCHAR(5) NOT NULL, 
	division VARCHAR(5) NOT NULL, 
	max_marks NUMERIC(5, 1) NOT NULL, 
	sort_order SMALLINT NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_question UNIQUE (exam_id, main_no, sub_label, division), 
	FOREIGN KEY(exam_id) REFERENCES examinations (id) ON DELETE CASCADE
);

CREATE TABLE question_marks (
	student_id INTEGER NOT NULL, 
	exam_id INTEGER NOT NULL, 
	answer_sheet_id INTEGER, 
	part VARCHAR(2) NOT NULL, 
	main_no SMALLINT NOT NULL, 
	sub_label VARCHAR(5) NOT NULL, 
	division VARCHAR(5) NOT NULL, 
	marks_obtained NUMERIC(5, 1), 
	max_marks NUMERIC(5, 1) NOT NULL, 
	attempt_status VARCHAR(15) NOT NULL, 
	ocr_confidence FLOAT, 
	verification_status VARCHAR(15) NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_mark UNIQUE (student_id, exam_id, main_no, sub_label, division), 
	FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE RESTRICT, 
	FOREIGN KEY(exam_id) REFERENCES examinations (id) ON DELETE RESTRICT, 
	FOREIGN KEY(answer_sheet_id) REFERENCES answer_sheets (id) ON DELETE RESTRICT
);
CREATE INDEX ix_question_marks_exam_id ON question_marks (exam_id);

CREATE TABLE scanning_history (
	answer_sheet_id INTEGER, 
	admin_id INTEGER, 
	file_name VARCHAR(255), 
	register_number VARCHAR(20), 
	exam_name VARCHAR(200), 
	action VARCHAR(30) NOT NULL, 
	ocr_status VARCHAR(20), 
	extraction_status VARCHAR(20), 
	verification_status VARCHAR(20), 
	error_message TEXT, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(answer_sheet_id) REFERENCES answer_sheets (id) ON DELETE SET NULL, 
	FOREIGN KEY(admin_id) REFERENCES admin_users (id) ON DELETE RESTRICT
);
CREATE INDEX ix_scanning_history_answer_sheet_id ON scanning_history (answer_sheet_id);
CREATE INDEX ix_scanning_history_register_number ON scanning_history (register_number);

CREATE TABLE student_results (
	student_id INTEGER NOT NULL, 
	exam_id INTEGER NOT NULL, 
	answer_sheet_id INTEGER, 
	part_a_total NUMERIC(6, 1) NOT NULL, 
	part_bc_total NUMERIC(6, 1) NOT NULL, 
	grand_total NUMERIC(6, 1) NOT NULL, 
	max_total NUMERIC(6, 1) NOT NULL, 
	percentage NUMERIC(5, 2) NOT NULL, 
	written_total NUMERIC(6, 1), 
	written_total_words VARCHAR(100), 
	pages_used SMALLINT, 
	status VARCHAR(15) NOT NULL, 
	verified_by INTEGER, 
	published_at DATETIME, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_result UNIQUE (student_id, exam_id), 
	FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE RESTRICT, 
	FOREIGN KEY(exam_id) REFERENCES examinations (id) ON DELETE RESTRICT, 
	FOREIGN KEY(answer_sheet_id) REFERENCES answer_sheets (id) ON DELETE RESTRICT, 
	FOREIGN KEY(verified_by) REFERENCES admin_users (id) ON DELETE RESTRICT
);
CREATE INDEX ix_student_results_exam_id ON student_results (exam_id);
CREATE INDEX ix_student_results_status ON student_results (status);
