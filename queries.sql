-- SeekCourse 核心查询与事务分步 SQL（参数顺序与 app/repositories 保持一致）

-- 1. 课程目录：课程与教师 JOIN，并计算当前学生是否已选
SELECT c.id, c.title, c.description, c.capacity, c.enrolled_count, c.revision,
       c.created_at, c.updated_at,
       u.id AS teacher_id, u.display_name AS teacher_display_name,
       CASE WHEN e.id IS NULL THEN 0 ELSE 1 END AS is_enrolled
FROM courses AS c
JOIN users AS u ON u.id = c.teacher_id
LEFT JOIN enrollments AS e ON e.course_id = c.id AND e.student_id = %s
WHERE c.title LIKE %s
ORDER BY c.id DESC
LIMIT %s OFFSET %s;

-- 2. 学生已选课程 JOIN
SELECT e.id AS enrollment_id, e.created_at AS enrollment_created_at,
       c.id, c.title, c.description, c.capacity, c.enrolled_count, c.revision,
       c.created_at, c.updated_at,
       u.id AS teacher_id, u.display_name AS teacher_display_name
FROM enrollments AS e
JOIN courses AS c ON c.id = e.course_id
JOIN users AS u ON u.id = c.teacher_id
WHERE e.student_id = %s
ORDER BY e.id DESC
LIMIT %s OFFSET %s;

-- 3. 课程统计：选课记录计数与公共资料计数分别聚合后 JOIN 课程
SELECT c.id, c.title, c.capacity, c.enrolled_count,
       COALESCE(e.enrollment_record_count, 0) AS enrollment_record_count,
       COALESCE(m.public_material_count, 0) AS public_material_count
FROM courses AS c
LEFT JOIN (
    SELECT course_id, COUNT(*) AS enrollment_record_count
    FROM enrollments
    WHERE course_id = %s
    GROUP BY course_id
) AS e ON e.course_id = c.id
LEFT JOIN (
    SELECT course_id, COUNT(*) AS public_material_count
    FROM materials
    WHERE course_id = %s AND visibility = 'public'
    GROUP BY course_id
) AS m ON m.course_id = c.id
WHERE c.id = %s;

-- 4. 选课事务分步 SQL
-- 4.1 锁定课程
SELECT id, teacher_id, capacity, enrolled_count, revision
FROM courses
WHERE id = %s
FOR UPDATE;

-- 4.2 检查重复选课
SELECT id FROM enrollments WHERE course_id = %s AND student_id = %s;

-- 4.3 插入选课记录并更新人数
INSERT INTO enrollments (student_id, course_id, created_at) VALUES (%s, %s, %s);
UPDATE courses SET enrolled_count = enrolled_count + 1 WHERE id = %s;

-- 5. 退课事务分步 SQL
-- 5.1 锁定课程并查询本人选课
SELECT id, teacher_id, capacity, enrolled_count, revision
FROM courses
WHERE id = %s
FOR UPDATE;
SELECT id FROM enrollments WHERE course_id = %s AND student_id = %s;

-- 5.2 删除选课记录（影响行数必须为 1）并更新人数
DELETE FROM enrollments WHERE id = %s AND course_id = %s AND student_id = %s;
UPDATE courses
SET enrolled_count = enrolled_count - 1
WHERE id = %s AND enrolled_count > 0;

-- 6. 修改课程事务分步 SQL
SELECT id, teacher_id, capacity, enrolled_count, revision
FROM courses
WHERE id = %s
FOR UPDATE;
UPDATE courses
SET title = %s, description = %s, capacity = %s,
    revision = revision + 1, updated_at = %s
WHERE id = %s AND revision = %s;

-- 7. 授权向量查询：一次 SQL 绑定选课、课程、资料可见性与所有者约束
SELECT mc.id AS chunk_id, mc.text, mc.page_number,
       m.id AS material_id, m.revision AS material_revision,
       m.title, m.visibility, L2_DISTANCE(mc.embedding, %s) AS distance
FROM enrollments AS e
JOIN materials AS m ON m.course_id = e.course_id
JOIN material_chunks AS mc ON mc.material_id = m.id
WHERE e.id = %s AND e.student_id = %s AND e.course_id = %s
  AND (m.visibility = 'public'
       OR (m.visibility = 'private' AND m.owner_id = %s))
ORDER BY distance ASC, mc.id ASC
LIMIT %s;
