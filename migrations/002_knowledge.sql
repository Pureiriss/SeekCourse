CREATE TABLE IF NOT EXISTS materials (
    id BIGINT NOT NULL AUTO_INCREMENT,
    course_id BIGINT NOT NULL,
    owner_id BIGINT NOT NULL,
    visibility VARCHAR(7) NOT NULL,
    title VARCHAR(120) NOT NULL,
    filename VARCHAR(180) NOT NULL,
    media_type VARCHAR(64) NOT NULL,
    size_bytes INT NOT NULL,
    content LONGBLOB NOT NULL,
    revision INT NOT NULL DEFAULT 1,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    KEY idx_materials_course_visibility (course_id, visibility, id),
    KEY idx_materials_owner_course_visibility (owner_id, course_id, visibility, id),
    CONSTRAINT fk_materials_course FOREIGN KEY (course_id) REFERENCES courses (id) ON DELETE RESTRICT,
    CONSTRAINT fk_materials_owner FOREIGN KEY (owner_id) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT chk_materials_visibility CHECK (visibility IN ('public', 'private')),
    CONSTRAINT chk_materials_size_bytes CHECK (size_bytes BETWEEN 1 AND 5242880),
    CONSTRAINT chk_materials_revision CHECK (revision > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS material_chunks (
    id BIGINT NOT NULL AUTO_INCREMENT,
    material_id BIGINT NOT NULL,
    ordinal INT NOT NULL,
    page_number INT NULL,
    text TEXT NOT NULL,
    embedding VECTOR(512) NOT NULL,
    PRIMARY KEY (id),
    -- SeekDB 1.4.1 hits internal error 4016 on parent DELETE when a child table combines
    -- a VECTOR INDEX, FK ON DELETE CASCADE, and a secondary index led by the FK column.
    UNIQUE KEY uq_material_chunks_ordinal_material (ordinal, material_id),
    VECTOR INDEX idx_material_chunks_embedding (embedding) WITH (distance=l2, type=hnsw),
    CONSTRAINT fk_material_chunks_material FOREIGN KEY (material_id) REFERENCES materials (id) ON DELETE CASCADE,
    CONSTRAINT chk_material_chunks_ordinal CHECK (ordinal >= 0),
    CONSTRAINT chk_material_chunks_page_number CHECK (page_number IS NULL OR page_number >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS qa_logs (
    id BIGINT NOT NULL AUTO_INCREMENT,
    enrollment_id BIGINT NOT NULL,
    question VARCHAR(1000) NOT NULL,
    status VARCHAR(20) NOT NULL,
    answer TEXT NOT NULL,
    model VARCHAR(100) NULL,
    citations JSON NOT NULL,
    context_sources JSON NOT NULL,
    created_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    KEY idx_qa_logs_enrollment (enrollment_id, id),
    CONSTRAINT fk_qa_logs_enrollment FOREIGN KEY (enrollment_id) REFERENCES enrollments (id) ON DELETE CASCADE,
    CONSTRAINT chk_qa_logs_status CHECK (status IN ('answered', 'no_context'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
