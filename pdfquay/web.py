"""用于本机 PDF 操作的 Flask 网页与 API。"""

import io
import json
import re
import unicodedata
import zipfile
from pathlib import Path

import pymupdf
from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from .core import (
    edit_metadata_bytes,
    extract_pages_bytes,
    bookmark_chapter_items_bytes,
    fit_pages_to_a4_bytes,
    merge_pdfs_bytes,
    parse_page_ranges,
    pdf_page_count_bytes,
    read_metadata_bytes,
    rotate_pages_bytes,
    split_batches_bytes,
    split_pages_bytes,
)
from .page_numbers import NumberingOptions, number_pages, preview_page
from .outline_editor import read_outline, write_outline
from .page_organizer import (
    duplex_page_mapping,
    organize_pages,
    reassemble_duplex_pages,
)

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 1024 * 1024


def _readable_filename_piece(value: str, fallback: str) -> str:
    basename = value.replace("\\", "/").rsplit("/", 1)[-1]
    safe = "".join(
        character
        for character in basename
        if unicodedata.category(character)[0] != "C"
        and character not in '/:*?"<>|'
    )
    safe = re.sub(r"\s+", " ", safe).strip(" .")
    return safe or fallback


def _unique_chapter_filename(title: str, used: set[str]) -> str:
    base = _readable_filename_piece(title, "章节").strip(" .") or "章节"
    candidate = f"{base}.pdf"
    suffix = 2
    while candidate.casefold() in used:
        candidate = f"{base} ({suffix}).pdf"
        suffix += 1
    used.add(candidate.casefold())
    return candidate


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD_BYTES

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        return jsonify(error="文件超过 50 MiB 上传限制。"), 413

    @app.get("/")
    def index():
        return render_template("index.html")

    def uploaded_pdf(*, reject_oversize: bool = False) -> tuple[bytes, str]:
        uploaded = request.files.get("file")
        if uploaded is None or not uploaded.filename:
            raise ValueError("请先选择一个 PDF 文件。")
        data = uploaded.stream.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            if reject_oversize:
                raise RequestEntityTooLarge()
            raise ValueError("文件超过 50 MiB 上传限制。")
        return data, uploaded.filename

    def uploaded_merge_pdfs() -> tuple[list[bytes], list[str]]:
        """Read repeated merge uploads while preserving their request order."""
        uploads = request.files.getlist("files")
        if not uploads:
            uploads = request.files.getlist("file")
        if len(uploads) < 2:
            raise ValueError("合并至少需要选择两个 PDF 文件。")

        sources: list[bytes] = []
        names: list[str] = []
        total_bytes = 0
        for index, uploaded in enumerate(uploads, start=1):
            filename = Path(uploaded.filename or "").name
            if not filename:
                raise ValueError(f"第 {index} 个文件未提供文件名，请重新选择。")
            try:
                data = uploaded.stream.read(MAX_UPLOAD_BYTES + 1)
            except Exception as error:
                raise ValueError(f"文件“{filename}”读取失败，请重试。") from error
            if len(data) > MAX_UPLOAD_BYTES:
                raise ValueError(f"文件“{filename}”超过 50 MiB 上传限制。")
            total_bytes += len(data)
            if total_bytes > MAX_UPLOAD_BYTES:
                raise ValueError("合并文件总大小超过 50 MiB 上传限制，请移除部分文件后重试。")
            sources.append(data)
            names.append(filename)
        return sources, names

    def uploaded_duplex_pdfs() -> tuple[bytes, str, bytes, str, bool]:
        uploads: list[tuple[bytes, str]] = []
        total_bytes = 0
        for side in ("front", "back"):
            uploaded = request.files.get(side)
            side_name = "正面" if side == "front" else "背面"
            if uploaded is None or not uploaded.filename:
                raise ValueError(f"请先选择{side_name} PDF 文件。")
            filename = Path(uploaded.filename).name
            try:
                data = uploaded.stream.read(MAX_UPLOAD_BYTES + 1)
            except Exception as error:
                raise ValueError(f"{side_name} PDF“{filename}”读取失败，请重试。") from error
            if len(data) > MAX_UPLOAD_BYTES:
                raise ValueError(f"{side_name} PDF“{filename}”超过 50 MiB 上传限制。")
            total_bytes += len(data)
            if total_bytes > MAX_UPLOAD_BYTES:
                raise ValueError("正反面 PDF 总大小超过 50 MiB 上传限制，请缩小文件后重试。")
            uploads.append((data, filename))

        raw_reverse = request.form.get("reverse_back", "").strip().lower()
        if raw_reverse in ("", "0", "false", "off", "no"):
            reverse_back = False
        elif raw_reverse in ("1", "true", "on", "yes"):
            reverse_back = True
        else:
            raise ValueError("背面页序选项无效，请重新选择后重试。")
        return uploads[0][0], uploads[0][1], uploads[1][0], uploads[1][1], reverse_back

    def duplex_mapping_from_form() -> tuple[
        bytes,
        bytes,
        str,
        str,
        list[dict[str, int | str]],
        bool,
    ]:
        front_pdf, front_name, back_pdf, back_name, reverse_back = uploaded_duplex_pdfs()
        try:
            front_pages = pdf_page_count_bytes(front_pdf)
        except ValueError as error:
            raise ValueError(f"正面 PDF“{front_name}”：{error}") from error
        try:
            back_pages = pdf_page_count_bytes(back_pdf)
        except ValueError as error:
            raise ValueError(f"背面 PDF“{back_name}”：{error}") from error
        source_names = (front_name, back_name)
        mapping = duplex_page_mapping(
            front_pages,
            back_pages,
            reverse_back,
            source_names=source_names,
        )
        return front_pdf, back_pdf, front_name, back_name, mapping, reverse_back

    def extraction_from_form(data: bytes) -> tuple[int, list[int]]:
        try:
            page_count = pdf_page_count_bytes(data)
        except ValueError:
            raise
        except Exception as error:
            raise ValueError("无法读取 PDF，请选择有效的 PDF 文件。") from error

        ranges = request.form.get("ranges")
        if ranges is None:
            ranges = request.form.get("pages", "")
        return page_count, parse_page_ranges(ranges, page_count)

    def merge_page_counts(sources: list[bytes], names: list[str]) -> list[dict[str, int | str]]:
        details: list[dict[str, int | str]] = []
        for source, name in zip(sources, names, strict=True):
            try:
                page_count = pdf_page_count_bytes(source)
            except ValueError as error:
                raise ValueError(f"文件“{name}”：{error}") from error
            details.append({"name": name, "page_count": page_count})
        return details

    def merge_order_from_form() -> list[dict[str, int]] | None:
        if "order" not in request.form:
            return None
        try:
            order = json.loads(request.form["order"])
        except (TypeError, json.JSONDecodeError) as error:
            raise ValueError("页面顺序格式无效，请提供 JSON 页面映射数组。") from error
        if not isinstance(order, list):
            raise ValueError("页面顺序格式无效，请提供 JSON 页面映射数组。")
        return order

    def organization_from_form(data: bytes) -> tuple[list[int], dict[int, int]]:
        try:
            order = json.loads(request.form.get("order", ""))
            rotation_values = json.loads(request.form.get("rotations", "[]"))
        except (TypeError, json.JSONDecodeError) as error:
            raise ValueError("页面顺序或旋转设置格式无效。") from error
        if not isinstance(order, list):
            raise ValueError("页面顺序格式无效。")
        if not isinstance(rotation_values, list):
            raise ValueError("页面旋转设置格式无效。")
        try:
            with pymupdf.open(stream=data, filetype="pdf") as document:
                page_count = document.page_count
        except Exception as error:
            raise ValueError("无法读取 PDF，请选择有效的 PDF 文件。") from error
        if len(rotation_values) != page_count:
            raise ValueError("页面旋转设置与原 PDF 页数不一致。")
        rotations = {
            page_number: angle
            for page_number, angle in enumerate(rotation_values, start=1)
            if angle != 0 and page_number in order
        }
        return order, rotations

    def options_from_form() -> NumberingOptions:
        try:
            start = int(request.form.get("start", "1"))
            skip = int(request.form.get("skip", "0"))
        except (TypeError, ValueError) as error:
            raise ValueError("起始编号和跳过页数须为整数。") from error
        return NumberingOptions(
            position=request.form.get("position", "center"),
            number_format=request.form.get("format", "number"),
            start=start,
            skip=skip,
        )

    def outline_tree(entries: list[dict]) -> list[dict]:
        roots: list[dict] = []
        current: dict | None = None
        for entry in entries:
            item = {"title": entry["title"], "page": entry["page"], "children": []}
            if entry["level"] == 1 or current is None:
                roots.append(item)
                current = item
            else:
                current["children"].append(item)
        return roots

    def outline_entries(tree: object) -> list[dict]:
        if not isinstance(tree, list):
            raise ValueError("书签目录格式无效。")
        entries: list[dict] = []
        for chapter in tree:
            if not isinstance(chapter, dict):
                raise ValueError("一级书签格式无效。")
            entries.append({"title": chapter.get("title"), "page": chapter.get("page"), "level": 1})
            children = chapter.get("children", [])
            if not isinstance(children, list):
                raise ValueError("二级书签格式无效。")
            for child in children:
                if not isinstance(child, dict):
                    raise ValueError("二级书签格式无效。")
                entries.append({"title": child.get("title"), "page": child.get("page"), "level": 2})
        return entries

    @app.post("/api/extract/info")
    def api_extract_info():
        try:
            data, _name = uploaded_pdf(reject_oversize=True)
            page_count, pages = extraction_from_form(data)
            return jsonify(page_count=page_count, pages=[page + 1 for page in pages])
        except RequestEntityTooLarge:
            raise
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法读取 PDF，请检查文件是否完整且未加密。"), 400

    @app.post("/api/extract/preview")
    def api_extract_preview():
        try:
            data, _name = uploaded_pdf(reject_oversize=True)
            _page_count, pages = extraction_from_form(data)
            try:
                output_page = int(request.form.get("page", "1"))
            except ValueError as error:
                raise ValueError("预览页码无效。") from error
            if output_page < 1 or output_page > len(pages):
                raise ValueError("预览页码超出最终页面范围。")

            with pymupdf.open(stream=data, filetype="pdf") as document:
                page = document[pages[output_page - 1]]
                scale = min(1200 / page.rect.width, 1200 / page.rect.height)
                png = page.get_pixmap(
                    matrix=pymupdf.Matrix(scale, scale), alpha=False
                ).tobytes("png")
            return app.response_class(
                png,
                mimetype="image/png",
                headers={"X-Page": str(output_page)},
            )
        except RequestEntityTooLarge:
            raise
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法生成预览，请检查 PDF 文件。"), 400

    @app.post("/api/extract-pages")
    @app.post("/api/extract/download")
    def api_extract_download():
        try:
            data, original_name = uploaded_pdf(reject_oversize=True)
            _page_count, pages = extraction_from_form(data)
            result = extract_pages_bytes(data, pages)
            safe_name = secure_filename(Path(original_name).name) or "文档.pdf"
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=f"已抽取_{safe_name}",
            )
        except RequestEntityTooLarge:
            raise
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法导出抽取后的 PDF，请检查文件并重试。"), 400

    @app.post("/api/split/download")
    def api_split_download():
        try:
            data, original_name = uploaded_pdf()
            page_count = pdf_page_count_bytes(data)
            range_specs = request.form.getlist("ranges")
            if not range_specs:
                raise ValueError("拆分至少需要指定一个页码范围。")
            page_groups = [
                parse_page_ranges(range_spec, page_count) for range_spec in range_specs
            ]
            split_pdfs = split_pages_bytes(data, page_groups)

            safe_name = secure_filename(Path(original_name).name) or "文档.pdf"
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            base_name = Path(safe_name).stem or "文档"
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, mode="w", compression=zipfile.ZIP_DEFLATED) as bundle:
                for index, pdf_bytes in enumerate(split_pdfs, start=1):
                    bundle.writestr(f"{base_name}_{index:02d}.pdf", pdf_bytes)

            return send_file(
                io.BytesIO(archive.getvalue()),
                mimetype="application/zip",
                as_attachment=True,
                download_name=f"已拆分_{base_name}.zip",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法导出拆分后的 PDF，请检查文件并重试。"), 400

    @app.post("/api/split/bookmarks/preview")
    def api_bookmark_split_preview():
        try:
            data, _original_name = uploaded_pdf(reject_oversize=True)
            items = bookmark_chapter_items_bytes(data)
            return jsonify(
                page_count=pdf_page_count_bytes(data),
                items=[
                    {
                        key: item[key]
                        for key in (
                            "id",
                            "title",
                            "start_page",
                            "end_page",
                            "page_count",
                        )
                    }
                    for item in items
                ],
            )
        except RequestEntityTooLarge:
            raise
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法读取一级书签，请检查 PDF 文件后重试。"), 400

    @app.post("/api/split/bookmarks/download")
    def api_bookmark_split_download():
        try:
            data, original_name = uploaded_pdf(reject_oversize=True)
            items = bookmark_chapter_items_bytes(data)
            requested_ids = request.form.getlist("item_ids")
            if not requested_ids:
                raise ValueError("请至少勾选一个前置页或章节。")
            if len(requested_ids) != len(set(requested_ids)):
                raise ValueError("章节选择包含重复项目，请重新选择。")

            by_id = {item["id"]: item for item in items}
            unknown_ids = [item_id for item_id in requested_ids if item_id not in by_id]
            if unknown_ids:
                raise ValueError("所选章节已失效，请重新上传并选择章节。")

            selected = [item for item in items if item["id"] in set(requested_ids)]
            split_pdfs = split_pages_bytes(
                data, [item["page_indexes"] for item in selected]
            )
            archive = io.BytesIO()
            used_names: set[str] = set()
            with zipfile.ZipFile(
                archive, mode="w", compression=zipfile.ZIP_DEFLATED
            ) as bundle:
                for index, (item, pdf_bytes) in enumerate(
                    zip(selected, split_pdfs, strict=True), start=1
                ):
                    bundle.writestr(
                        f"{index:02d}_{_unique_chapter_filename(item['title'], used_names)}",
                        pdf_bytes,
                    )

            source_stem = Path(_readable_filename_piece(original_name, "文档")).stem
            source_stem = _readable_filename_piece(source_stem, "文档")
            return send_file(
                io.BytesIO(archive.getvalue()),
                mimetype="application/zip",
                as_attachment=True,
                download_name=f"已拆分章节_{source_stem}.zip",
            )
        except RequestEntityTooLarge:
            raise
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法导出所选章节，请检查 PDF 文件后重试。"), 400

    @app.post("/api/batch-split/download")
    def api_batch_split_download():
        try:
            raw_pages_per_file = request.form.get("pages_per_file")
            if raw_pages_per_file is None:
                raise ValueError("请填写每卷页数。")
            raw_pages_per_file = raw_pages_per_file.strip()
            if not re.fullmatch(r"[0-9]+", raw_pages_per_file):
                raise ValueError("每卷页数必须是大于或等于 1 的正整数。")
            try:
                pages_per_file = int(raw_pages_per_file)
            except ValueError as error:
                raise ValueError("每卷页数必须是大于或等于 1 的正整数。") from error
            if pages_per_file < 1:
                raise ValueError("每卷页数必须是大于或等于 1 的正整数。")

            data, original_name = uploaded_pdf(reject_oversize=True)
            batches = split_batches_bytes(data, pages_per_file)
            safe_name = secure_filename(Path(original_name).name) or "文档.pdf"
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            base_name = Path(safe_name).stem or "文档"
            archive = io.BytesIO()
            with zipfile.ZipFile(
                archive, mode="w", compression=zipfile.ZIP_DEFLATED
            ) as bundle:
                for index, ((start, end), pdf_bytes) in enumerate(batches, start=1):
                    bundle.writestr(
                        f"{base_name}_{index:02d}_{start}-{end}.pdf", pdf_bytes
                    )

            return send_file(
                io.BytesIO(archive.getvalue()),
                mimetype="application/zip",
                as_attachment=True,
                download_name=f"已分卷_{base_name}.zip",
            )
        except RequestEntityTooLarge:
            raise
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法导出分卷后的 PDF，请检查文件并重试。"), 400

    @app.post("/api/rotate/download")
    def api_rotate_download():
        try:
            data, original_name = uploaded_pdf(reject_oversize=True)
            page_count = pdf_page_count_bytes(data)
            pages = parse_page_ranges(request.form.get("ranges", ""), page_count)
            try:
                angle = int(request.form.get("angle", ""))
            except (TypeError, ValueError) as error:
                raise ValueError("旋转角度无效，请选择 90、180 或 270 度。") from error
            if angle not in {90, 180, 270}:
                raise ValueError("旋转角度仅支持 90、180 或 270 度。")

            result = rotate_pages_bytes(data, pages, angle)
            safe_name = secure_filename(Path(original_name).name) or "文档.pdf"
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=f"已旋转_{safe_name}",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except RequestEntityTooLarge as error:
            return too_large(error)
        except Exception:
            return jsonify(error="无法导出旋转后的 PDF，请检查文件并重试。"), 400

    @app.post("/api/a4/download")
    def api_a4_download():
        try:
            data, original_name = uploaded_pdf(reject_oversize=True)
            orientation = request.form.get("orientation", "portrait")
            result = fit_pages_to_a4_bytes(data, orientation)
            safe_name = _readable_filename_piece(original_name, "文档")
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=f"A4打印副本_{safe_name}",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except RequestEntityTooLarge as error:
            return too_large(error)
        except Exception:
            return jsonify(error="无法生成 A4 打印副本，请检查文件并重试。"), 400

    @app.post("/api/merge/info")
    def api_merge_info():
        try:
            sources, names = uploaded_merge_pdfs()
            files = merge_page_counts(sources, names)
            return jsonify(files=files, total_pages=sum(item["page_count"] for item in files))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法读取待合并的 PDF，请检查文件并重试。"), 400

    @app.post("/api/merge/download")
    def api_merge_download():
        try:
            sources, names = uploaded_merge_pdfs()
            result = merge_pdfs_bytes(sources, names, merge_order_from_form())
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name="已合并_合并文档.pdf",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法合并 PDF，请检查文件并重试。"), 400

    @app.post("/api/merge/preview")
    def api_merge_preview():
        try:
            sources, names = uploaded_merge_pdfs()
            order = merge_order_from_form()
            result = merge_pdfs_bytes(sources, names, order)
            try:
                output_page = int(request.form.get("page", "1"))
            except ValueError as error:
                raise ValueError("预览页码无效。") from error
            with pymupdf.open(stream=result, filetype="pdf") as document:
                if output_page < 1 or output_page > document.page_count:
                    raise ValueError("预览页码超出最终页面范围。")
                page = document[output_page - 1]
                scale = min(1200 / page.rect.width, 1200 / page.rect.height)
                png = page.get_pixmap(
                    matrix=pymupdf.Matrix(scale, scale), alpha=False
                ).tobytes("png")
            return app.response_class(
                png,
                mimetype="image/png",
                headers={"X-Page": str(output_page)},
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法生成合并预览，请检查 PDF 文件。"), 400

    @app.post("/api/duplex/info")
    def api_duplex_info():
        try:
            (
                _front_pdf,
                _back_pdf,
                _front_name,
                _back_name,
                mapping,
                reverse_back,
            ) = duplex_mapping_from_form()
            return jsonify(
                valid=True,
                front_pages=sum(item["side"] == "front" for item in mapping),
                back_pages=sum(item["side"] == "back" for item in mapping),
                output_pages=len(mapping),
                reverse_back=reverse_back,
                mapping=mapping,
            )
        except ValueError as error:
            return jsonify(valid=False, error=str(error))
        except Exception:
            return jsonify(error="无法读取双面扫描 PDF，请检查文件是否完整且未加密。"), 400

    @app.post("/api/duplex/download")
    def api_duplex_download():
        try:
            (
                front_pdf,
                back_pdf,
                front_name,
                back_name,
                mapping,
                _reverse_back,
            ) = duplex_mapping_from_form()
            result = reassemble_duplex_pages(
                front_pdf,
                back_pdf,
                mapping,
                source_names=(front_name, back_name),
            )
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name="双面扫描重组结果.pdf",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法重组双面扫描 PDF，请检查文件并重试。"), 400

    @app.post("/api/info")
    def api_info():
        try:
            data, _name = uploaded_pdf()
            with pymupdf.open(stream=data, filetype="pdf") as document:
                if document.needs_pass:
                    raise ValueError("该 PDF 有密码保护，暂不支持处理。")
                return jsonify(pages=document.page_count)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法读取该 PDF，请检查文件是否完整且未加密。"), 400

    @app.post("/api/metadata/info")
    def api_metadata_info():
        try:
            data, _name = uploaded_pdf(reject_oversize=True)
            return jsonify(metadata=read_metadata_bytes(data))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法读取该 PDF，请检查文件是否完整且未加密。"), 400

    @app.post("/api/metadata/edit")
    def api_metadata_edit():
        try:
            data, _original_name = uploaded_pdf(reject_oversize=True)
            try:
                updates = json.loads(request.form.get("updates", ""))
            except (TypeError, json.JSONDecodeError) as error:
                raise ValueError("元数据修改内容无效，请提供非空 JSON 对象。") from error
            if not isinstance(updates, dict) or not updates:
                raise ValueError("元数据修改内容无效，请提供非空 JSON 对象。")

            result = edit_metadata_bytes(data, updates)
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name="metadata-edited.pdf",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法编辑 PDF 元数据，请检查文件并重试。"), 400

    @app.post("/api/organize/info")
    def api_organize_info():
        try:
            data, _name = uploaded_pdf()
            with pymupdf.open(stream=data, filetype="pdf") as document:
                if document.needs_pass:
                    raise ValueError("该 PDF 有密码保护，暂不支持处理。")
                if document.page_count < 1:
                    raise ValueError("PDF 中没有可整理的页面。")
                return jsonify(
                    page_count=document.page_count,
                    rotations=[0] * document.page_count,
                )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法读取该 PDF，请检查文件是否完整且未加密。"), 400

    @app.post("/api/organize/preview")
    def api_organize_preview():
        try:
            data, _name = uploaded_pdf()
            order, rotations = organization_from_form(data)
            organized = organize_pages(data, order, rotations)
            try:
                output_page = int(request.form.get("page", "1"))
            except ValueError as error:
                raise ValueError("预览页码无效。") from error
            if output_page < 1 or output_page > len(order):
                raise ValueError("预览页码超出最终页面范围。")
            with pymupdf.open(stream=organized, filetype="pdf") as document:
                page = document[output_page - 1]
                scale = min(1200 / page.rect.width, 1200 / page.rect.height)
                png = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")
            return app.response_class(png, mimetype="image/png")
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法生成预览，请检查 PDF 文件。"), 400

    @app.post("/api/organize/download")
    def api_organize_download():
        try:
            data, original_name = uploaded_pdf()
            order, rotations = organization_from_form(data)
            result = organize_pages(data, order, rotations)
            safe_name = secure_filename(Path(original_name).name) or "文档.pdf"
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=f"已整理_{safe_name}",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法导出整理后的 PDF，请检查文件并重试。"), 400

    @app.post("/api/preview")
    def api_preview():
        try:
            data, _name = uploaded_pdf()
            options = options_from_form()
            try:
                page_index = int(request.form.get("page", "0"))
            except ValueError as error:
                raise ValueError("预览页码无效。") from error
            png = preview_page(data, options, page_index=page_index, max_width=1200)
            return app.response_class(png, mimetype="image/png")
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法生成预览，请检查 PDF 文件。"), 400

    @app.post("/api/number-pages")
    def api_number_pages():
        try:
            data, original_name = uploaded_pdf()
            result = number_pages(data, options_from_form())
            safe_name = secure_filename(Path(original_name).name) or "文档.pdf"
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=f"已编号_{safe_name}",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法导出 PDF，请检查文件并重试。"), 400

    @app.post("/api/outline")
    def api_outline():
        try:
            data, _name = uploaded_pdf()
            return jsonify(outline=outline_tree(read_outline(data)))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法读取 PDF 书签，请检查文件并重试。"), 400

    @app.post("/api/outline/download")
    def api_outline_download():
        try:
            data, original_name = uploaded_pdf()
            try:
                tree = json.loads(request.form.get("outline", ""))
            except (TypeError, json.JSONDecodeError) as error:
                raise ValueError("书签目录格式无效。") from error
            result = write_outline(data, outline_entries(tree))
            safe_name = secure_filename(Path(original_name).name) or "文档.pdf"
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"
            return send_file(
                io.BytesIO(result),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=f"已添加书签_{safe_name}",
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            return jsonify(error="无法导出带书签的 PDF，请检查文件并重试。"), 400

    return app
