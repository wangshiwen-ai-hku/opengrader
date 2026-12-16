import os
import sys
import time
import subprocess
import threading
from pathlib import Path
from typing import Dict, Any, Optional, List

try:
    from . import config
    from .store import store
    from .ai.engine import grade_student, verify_single_error, locate_question_on_page
except ImportError:
    import config
    from store import store
    from ai.engine import grade_student, verify_single_error, locate_question_on_page


def notify_mac(title: str, subtitle: str, message: str, sound: str = "Ping"):
    """Send a non-blocking macOS system banner notification with sound (no-op on non-macOS)."""
    if sys.platform != "darwin":
        return
    try:
        clean_msg = message.replace('"', '\\"').replace("'", "’").replace("\n", " ")
        clean_title = title.replace('"', '\\"').replace("'", "’")
        clean_sub = subtitle.replace('"', '\\"').replace("'", "’")
        script = f'display notification "{clean_msg}" with title "{clean_title}" subtitle "{clean_sub}" sound name "{sound}"'
        subprocess.run(["osascript", "-e", script], timeout=5)
    except Exception as e:
        print(f"[AutoPilot] notify_mac error: {e}")


class AutoPilot:
    def __init__(self):
        self.is_running = False
        self.stop_requested = False
        self.start_index = 0
        self.end_index = 0
        self.current_index = 0
        self.total_target = 0
        self.auto_accepted_count = 0
        self.doubt_count = 0
        self.skipped_count = 0
        self.current_student_name = ""
        self.current_student_id = ""
        self.model_name = getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")
        self.status_detail = "就绪"
        self.doubt_records: List[Dict[str, Any]] = []
        self._thread: Optional[threading.Thread] = None

    def get_progress(self) -> Dict[str, Any]:
        return {
            "is_running": self.is_running,
            "start_index": self.start_index,
            "end_index": self.end_index,
            "start_no": self.start_index + 1,
            "end_no": self.end_index + 1,
            "current_index": self.current_index,
            "current_no": self.current_index + 1,
            "total_target": self.total_target,
            "auto_accepted_count": self.auto_accepted_count,
            "doubt_count": self.doubt_count,
            "skipped_count": self.skipped_count,
            "current_student_name": self.current_student_name,
            "current_student_id": self.current_student_id,
            "model_name": self.model_name,
            "status_detail": self.status_detail,
            "doubt_records": self.doubt_records[-15:]  # recent 15
        }

    def find_first_ungraded_no(self) -> int:
        """Find the 1-based index of the first student who has a submission but no confirmed grade."""
        students = store.get_all()
        for idx, s in enumerate(students):
            has_score = s.get("has_score") or (s.get("grade") is not None and s.get("grade") != "")
            if not has_score and s.get("has_submission"):
                return idx + 1
        return 1

    def start(
        self,
        start_student_no: Optional[int] = None,
        end_student_no: Optional[int] = None,
        model_name: Optional[str] = None,
        force: bool = False
    ) -> bool:
        """
        Start AutoPilot:
        - Automatically coordinated with pre-grading.
        - Automatically skips already graded assignments (unless force=True).
        - Automatically skips doubtful students without blocking.
        - Targets up to end_student_no (defaults to full student roster).
        - force: if True, re-evaluates and replaces previous grades/stamps.
        """
        if self.is_running:
            return False

        store.load()
        students = store.get_all()
        if start_student_no is None or start_student_no < 1:
            start_student_no = self.find_first_ungraded_no()

        if end_student_no is None or end_student_no < start_student_no or end_student_no > len(students):
            end_student_no = len(students)

        self.is_running = True
        self.stop_requested = False
        self.start_index = max(0, start_student_no - 1)
        self.end_index = min(len(students) - 1, end_student_no - 1)
        self.current_index = self.start_index
        self.auto_accepted_count = 0
        self.doubt_count = 0
        self.skipped_count = 0
        self.doubt_records = []
        self.model_name = model_name or getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")
        self.total_target = (self.end_index - self.start_index) + 1
        self.status_detail = f"AutoPilot 正在启动 (第 {start_student_no} ~ {end_student_no} 份)..."

        def worker():
            try:
                target_student = students[self.end_index] if self.end_index < len(students) else {}
                target_name = target_student.get("name", f"第 {self.end_index + 1} 位")
                notify_mac(
                    "🤖 OpenGrader AutoPilot 已启动",
                    f"目标范围: 第 {start_student_no} 份 → 第 {end_student_no} 份 ({target_name})",
                    "全自动代批中：自动跳过已批改，正常作业自动盖章保存，存疑作业自动跳过留待集中 Review。",
                    sound="Glass"
                )

                for idx in range(self.start_index, self.end_index + 1):
                    if self.stop_requested:
                        self.status_detail = "AutoPilot 已手动暂停"
                        break

                    s = students[idx]
                    student_num = idx + 1
                    self.current_index = idx
                    self.current_student_name = s.get("name", "")
                    self.current_student_id = str(s.get("uni_no") or s.get("id"))

                    # If already scored, do not overwrite unless force is requested
                    has_score = s.get("has_score") or (s.get("grade") is not None and s.get("grade") != "")
                    if has_score and not force:
                        self.skipped_count += 1
                        self.status_detail = f"第 {student_num} 份 ({self.current_student_name}) 已有成绩({s.get('grade')})，跳过"
                        continue

                    # If no submission, skip
                    if not s.get("has_submission") or not s.get("pdf_filename"):
                        self.skipped_count += 1
                        self.status_detail = f"第 {student_num} 份 ({self.current_student_name}) 未提交作业，跳过"
                        continue

                    # 1. Pipeline coordination: check if pre-grading AI is available
                    sug = s.get("ai_suggestion")
                    if not sug:
                        # Stamping speed caught up with pre-grading! Generate now!
                        self.status_detail = f"正在为第 {student_num}/{self.end_index + 1} 份 ({self.current_student_name}) 生成预评分析..."
                        print(f"\n[AutoPilot] 🌐 实时调用预评: 第 {student_num} 份 ({self.current_student_name}) [模型: {self.model_name}]...")
                        try:
                            sug = grade_student(s["id"], model_name=self.model_name)
                        except Exception as ge:
                            print(f"[AutoPilot] 评阅出错 {s['name']}: {ge}")
                            self.doubt_count += 1
                            self.doubt_records.append({
                                "no": student_num,
                                "name": self.current_student_name,
                                "id": self.current_student_id,
                                "reason": f"模型调用失败: {ge}",
                                "status": "ERROR"
                            })
                            notify_mac(
                                "OpenGrader 跳过异常项",
                                f"第 {student_num} 份 {self.current_student_name}",
                                f"模型调用出错，已跳过留待集中复核",
                                sound="Basso"
                            )
                            continue

                    # 2. Check for doubts (存疑检测)
                    suggested_grade = sug.get("suggested_grade", "A+")
                    confidence = sug.get("confidence", "HIGH")
                    error_count = sug.get("error_count", 0)
                    summary = sug.get("summary", "")
                    remark = sug.get("remark", "")
                    questions = sug.get("questions", [])

                    is_doubt = False
                    doubt_reasons = []

                    # Non-high confidence
                    if confidence != "HIGH":
                        is_doubt = True
                        doubt_reasons.append(f"AI 置信度为 {confidence}")

                    # Abnormally low grade requires human review
                    if suggested_grade in ("C+", "C", "D", "F", "0"):
                        is_doubt = True
                        doubt_reasons.append(f"推荐分数较低 ({suggested_grade})")

                    # Check for keywords indicating uncertainty or handwriting issues
                    doubt_keywords = ("doubt", "uncertain", "illegible", "unclear", "ambiguous", "hard to read", "dispute", "存疑", "不确定", "模糊")
                    for q in questions:
                        note = (q.get("note") or "").lower()
                        status = q.get("status", "")
                        if status in ("PARTIAL", "INCORRECT"):
                            if any(k in note for k in doubt_keywords):
                                is_doubt = True
                                doubt_reasons.append(f"{q.get('q')} 存疑/模糊: {q.get('note')}")

                    # 3. Gemini 3.7 Deep Verification for Each Proposed Error
                    # 对每个初评扣分点进行 3.7 高级模型深度仲裁复核与精确定位
                    error_list = sug.get("error_list", [])
                    verified_errors = []
                    pdf_path = store.get_pdf_path(s["id"], graded=False)

                    if error_list and not is_doubt:
                        self.status_detail = f"🔬 Gemini 3.7 正在对第 {student_num} 份 ({self.current_student_name}) 的 {len(error_list)} 处错题进行深度仲裁校验与定位..."
                        print(f"[AutoPilot 3.7校验] 启动复核: 第 {student_num} 份 ({self.current_student_name}) 共有 {len(error_list)} 处待校验扣分点...")
                        
                        for err_idx, err in enumerate(error_list):
                            q_label = err.get("q") or err.get("sub_part") or f"Error{err_idx+1}"
                            page = int(err.get("page", 1))
                            try:
                                v_res = verify_single_error(
                                    student_id=s["id"],
                                    error_item=err,
                                    verifier_model="gemini-3.7-flash"
                                )
                                v_status = v_res.get("status", "ACCEPTED")
                                v_conf = v_res.get("confidence", "HIGH")

                                if v_conf == "LOW":
                                    is_doubt = True
                                    doubt_reasons.append(f"3.7 校验对 {q_label} 置信度较低: {v_res.get('verdict_zh')}")
                                    break

                                if v_status == "REJECTED":
                                    # 3.7 权威驳回扣分：判定学生推导在数学上等效正确，属于初判误判
                                    print(f"  [3.7 驳回误判] {q_label}: {v_res.get('verdict_zh')}")
                                    continue
                                else:
                                    # 3.7 确认扣分 (ACCEPTED 或 MODIFIED)
                                    print(f"  [3.7 确认扣分] {q_label}: {v_res.get('verdict_zh')} -> {v_res.get('revised_detail_en')}")
                                    
                                    # 智能视觉定位：
                                    # 1) 优先尝试 PyMuPDF 真实文字检索
                                    loc = locate_question_on_page(pdf_path, page, q_label) if pdf_path else None
                                    if loc:
                                        x_pct, y_pct = loc
                                    # 2) 其次使用 Gemini 3.7 视觉识别坐标
                                    elif v_res.get("x_pct") is not None and v_res.get("y_pct") is not None:
                                        try:
                                            x_pct = max(0.05, min(0.85, float(v_res["x_pct"])))
                                            y_pct = max(0.05, min(0.85, float(v_res["y_pct"])))
                                        except Exception:
                                            x_pct, y_pct = None, None
                                    else:
                                        x_pct, y_pct = None, None

                                    # 3) 规则兜底：分栏版面自适应布局（避免全部堆叠在左侧 0.12）
                                    if x_pct is None or y_pct is None:
                                        import re
                                        m = re.search(r'\d+', q_label)
                                        q_num = int(m.group(0)) if m else (err_idx + 1)
                                        if q_num in (1, 2, 3, 4):
                                            x_pct = 0.10
                                            y_pct = min(0.85, 0.15 + (q_num - 1) * 0.22)
                                        elif q_num in (5, 6, 7):
                                            x_pct = 0.38
                                            y_pct = min(0.85, 0.15 + (q_num - 5) * 0.28)
                                        else:
                                            x_pct = 0.68
                                            y_pct = min(0.85, 0.15 + (q_num - 8) * 0.25)

                                    # 权威评语内容（严禁出现空评语）
                                    feedback_text = (
                                        v_res.get("revised_detail_en")
                                        or err.get("detail_en")
                                        or err.get("detail_zh")
                                        or err.get("title_zh")
                                        or "Arithmetic / deduction error"
                                    ).strip()

                                    verified_errors.append({
                                        "q": q_label,
                                        "page": page,
                                        "text": feedback_text,
                                        "x_pct": x_pct,
                                        "y_pct": y_pct,
                                        "deduction": v_res.get("confirmed_deduction_tiers", 1)
                                    })
                            except Exception as ve:
                                print(f"[AutoPilot 3.7校验] 复核异常 {s['name']} {q_label}: {ve}")
                                # 保守采纳
                                verified_errors.append({
                                    "q": q_label,
                                    "page": page,
                                    "text": err.get("detail_en") or err.get("detail_zh") or "Check step logic",
                                    "x_pct": 0.38,
                                    "y_pct": min(0.85, 0.25 + err_idx * 0.20),
                                    "deduction": 1
                                })

                        # 重新计算等级：如果所有错误都被 3.7 驳回，成绩恢复为 A+
                        if error_list and not verified_errors and not is_doubt:
                            suggested_grade = "A+"
                            error_count = 0
                            remark = "Verified by Gemini 3.7: All solutions mathematically correct."
                            print(f"[AutoPilot 3.7校验] 🎉 经 3.7 复核，该生全部错题被判定为等价正确，授予满分 A+！")
                        elif verified_errors:
                            error_count = len(verified_errors)
                            # 根据确认扣分项数动态确定等级
                            if error_count == 1:
                                suggested_grade = "A"
                            elif error_count == 2:
                                suggested_grade = "A-"
                            elif error_count == 3:
                                suggested_grade = "B+"
                            elif error_count >= 4:
                                suggested_grade = "B"
                            remark = f"Verified: {error_count} minor error(s) found in {', '.join(e['q'] for e in verified_errors)}."

                    # 4. Handle Clean Pass vs Doubt Skip
                    if is_doubt:
                        # ==========================================
                        # 存疑逻辑：直接跳过！不打分、不盖章！
                        # 完整保留 AI 分析结果，留待老师后续集中 Review
                        # ==========================================
                        self.doubt_count += 1
                        reason_summary = "；".join(doubt_reasons)
                        self.doubt_records.append({
                            "no": student_num,
                            "name": self.current_student_name,
                            "id": self.current_student_id,
                            "reason": reason_summary,
                            "suggested": suggested_grade,
                            "status": "DOUBT_SKIPPED"
                        })
                        review_data = {
                            "status": "DOUBT_SKIPPED",
                            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "model": self.model_name,
                            "suggested_grade": suggested_grade,
                            "reasons": doubt_reasons,
                            "reason_summary": reason_summary,
                            "action_taken": "存疑自动跳过留审 (未打分、未盖章)",
                            "error_count": len(error_list),
                            "unverified_errors": [
                                {"q": e.get("q") or e.get("sub_part"), "detail": e.get("detail_zh") or e.get("detail_en")}
                                for e in error_list
                            ]
                        }
                        store.set_autopilot_review(s["id"], review_data)
                        self.status_detail = f"⚠️ 第 {student_num} 份 ({self.current_student_name}) 存疑跳过 [{suggested_grade}]: {reason_summary}"
                        notify_mac(
                            "OpenGrader 存疑跳过",
                            f"第 {student_num} 份 {self.current_student_name} (推荐 {suggested_grade})",
                            f"{reason_summary}，已保留未打分状态供后续集中 Review",
                            sound="Tink"
                        )
                    else:
                        # ==========================================
                        # 正常作业：自动生成 3.7 校验后的精确批注标签，盖章并保存！
                        # ==========================================
                        annotations = []
                        for err_idx, v_err in enumerate(verified_errors):
                            annotations.append({
                                "id": f"ann_ai_{int(time.time()*1000)}_{err_idx}",
                                "page": v_err["page"],
                                "type": "error",
                                "q": v_err["q"],
                                "text": v_err["text"],
                                "x_pct": v_err["x_pct"],
                                "y_pct": v_err["y_pct"]
                            })

                        try:
                            store.set_grade(
                                s["id"],
                                grade=suggested_grade,
                                remark=remark,
                                auto_stamp=True,
                                annotations=annotations
                            )
                            review_data = {
                                "status": "ACCEPTED",
                                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                                "model": self.model_name,
                                "grade": suggested_grade,
                                "remark": remark,
                                "action_taken": f"已自动盖章赋分: {suggested_grade}",
                                "verified_errors": verified_errors,
                                "rejected_errors": [
                                    {"q": e.get("q") or e.get("sub_part"), "reason": "3.7 权威驳回初评误判，判定数学推导成立"}
                                    for e in error_list
                                    if not any(v["q"] == (e.get("q") or e.get("sub_part")) for v in verified_errors)
                                ]
                            }
                            store.set_autopilot_review(s["id"], review_data)
                            self.auto_accepted_count += 1
                            self.status_detail = f"✅ 已自动盖章第 {student_num} 份 ({self.current_student_name} → {suggested_grade})"
                            print(f"[AutoPilot] ✅ 成功盖章保存第 {student_num} 份: {self.current_student_name} → {suggested_grade} (标注 {len(annotations)} 处)")

                            # Send light notification periodically
                            if self.auto_accepted_count % 5 == 0 or error_count > 0:
                                notify_mac(
                                    "OpenGrader 自动接管进度",
                                    f"第 {student_num}/{self.end_index + 1} 份 {self.current_student_name}",
                                    f"评级: {suggested_grade} (批注: {error_count}处) 已校验盖章保存",
                                    sound="Pop"
                                )
                        except Exception as se:
                            print(f"[AutoPilot] 盖章保存失败 {s['name']}: {se}")

                    time.sleep(0.5)

            except Exception as e:
                import traceback
                traceback.print_exc()
                self.status_detail = f"AutoPilot 发生异常: {e}"
                notify_mac("OpenGrader 异常中断", "AutoPilot 中断", str(e), sound="Sosumi")
            finally:
                self.is_running = False
                end_label = f"第 {self.end_index + 1} 份 ({students[self.end_index].get('name', '')})" if self.end_index < len(students) else ""
                final_msg = f"AutoPilot 已到达目标 {end_label}！自动盖章: {self.auto_accepted_count} 份，存疑跳过: {self.doubt_count} 份。"
                self.status_detail = final_msg
                notify_mac("🎉 OpenGrader AutoPilot 目标达成", f"已完成至 {end_label}", final_msg, sound="Hero")

        self._thread = threading.Thread(target=worker, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self.stop_requested = True

    def arbitrate_student(self, student_id: str, verifier_model: str = "gemini-3.7-flash") -> Dict[str, Any]:
        """
        Arbitrate a single student's submission using Gemini 3.7 Flash:
        1. Evaluate or retrieve preliminary AI suggestions.
        2. Deeply arbitrate each error with Gemini 3.7 Flash.
        3. Dismiss false positives (REJECTED), confirm or refine genuine errors (ACCEPTED/MODIFIED).
        4. Dynamically compute final grade, auto-stamp on PDF, and record into store.
        """
        store.load()
        s = store.get_by_id(student_id)
        if not s:
            raise ValueError(f"Student {student_id} not found")
        if not s.get("has_submission") or not s.get("pdf_filename"):
            raise ValueError(f"Student {s.get('name')} has no submission file")

        sug = s.get("ai_suggestion")
        if not sug:
            print(f"[AutoPilot Arbitrate] 实时为 {s.get('name')} 生成预评...")
            sug = grade_student(s["id"], model_name="gemini-3.5-flash")

        error_list = sug.get("error_list", [])
        pdf_path = store.get_pdf_path(s["id"], graded=False)

        rejected_errors = []
        verified_errors = []

        if error_list:
            for err_idx, err in enumerate(error_list):
                q_label = err.get("q") or err.get("sub_part") or f"Error{err_idx+1}"
                page = int(err.get("page", 1))
                try:
                    v_res = verify_single_error(
                        student_id=s["id"],
                        error_item=err,
                        verifier_model=verifier_model
                    )
                    v_status = v_res.get("status", "ACCEPTED")

                    if v_status == "REJECTED":
                        rejected_errors.append({
                            "q": q_label,
                            "page": page,
                            "reason": v_res.get("verdict_zh") or "学生解答在数学上等效正确，属于初判误判",
                            "orig_error": err
                        })
                    else:
                        loc = locate_question_on_page(pdf_path, page, q_label) if pdf_path else None
                        if loc:
                            x_pct, y_pct = loc
                        elif v_res.get("x_pct") is not None and v_res.get("y_pct") is not None:
                            try:
                                x_pct = max(0.05, min(0.85, float(v_res["x_pct"])))
                                y_pct = max(0.05, min(0.85, float(v_res["y_pct"])))
                            except Exception:
                                x_pct, y_pct = None, None
                        else:
                            x_pct, y_pct = None, None

                        if x_pct is None or y_pct is None:
                            import re
                            m = re.search(r'\d+', q_label)
                            q_num = int(m.group(0)) if m else (err_idx + 1)
                            if q_num in (1, 2, 3, 4):
                                x_pct = 0.10
                                y_pct = min(0.85, 0.15 + (q_num - 1) * 0.22)
                            elif q_num in (5, 6, 7):
                                x_pct = 0.38
                                y_pct = min(0.85, 0.15 + (q_num - 5) * 0.28)
                            else:
                                x_pct = 0.68
                                y_pct = min(0.85, 0.15 + (q_num - 8) * 0.25)

                        feedback_text = (
                            v_res.get("revised_detail_en")
                            or err.get("detail_en")
                            or err.get("detail_zh")
                            or err.get("title_zh")
                            or "Arithmetic / deduction error"
                        ).strip()

                        verified_errors.append({
                            "q": q_label,
                            "page": page,
                            "text": feedback_text,
                            "x_pct": x_pct,
                            "y_pct": y_pct,
                            "deduction": v_res.get("confirmed_deduction_tiers", 1),
                            "verdict_zh": v_res.get("verdict_zh", "")
                        })
                except Exception as ve:
                    print(f"[AutoPilot Arbitrate] 校验异常 {q_label}: {ve}")
                    verified_errors.append({
                        "q": q_label,
                        "page": page,
                        "text": err.get("detail_en") or "Check step logic",
                        "x_pct": 0.38,
                        "y_pct": min(0.85, 0.25 + err_idx * 0.20),
                        "deduction": 1,
                        "verdict_zh": "兜底维持扣分"
                    })

        # Calculate final grade
        if not verified_errors:
            suggested_grade = "A+"
            remark = "Verified by Gemini 3.7: All solutions mathematically correct."
        else:
            error_count = len(verified_errors)
            if error_count == 1:
                suggested_grade = "A"
            elif error_count == 2:
                suggested_grade = "A-"
            elif error_count == 3:
                suggested_grade = "B+"
            elif error_count == 4:
                suggested_grade = "B"
            elif error_count == 5:
                suggested_grade = "B-"
            else:
                suggested_grade = "C+"
            remark = f"Verified: {error_count} minor error(s) found in {', '.join(e['q'] for e in verified_errors)}."

        # Generate annotations
        annotations = []
        for err_idx, v_err in enumerate(verified_errors):
            annotations.append({
                "id": f"ann_ai_{int(time.time()*1000)}_{err_idx}",
                "page": v_err["page"],
                "type": "error",
                "q": v_err["q"],
                "text": v_err["text"],
                "x_pct": v_err["x_pct"],
                "y_pct": v_err["y_pct"]
            })

        updated = store.set_grade(
            student_id,
            grade=suggested_grade,
            remark=remark,
            auto_stamp=True,
            annotations=annotations
        )

        review_data = {
            "status": "ACCEPTED",
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "model": verifier_model,
            "grade": suggested_grade,
            "remark": remark,
            "action_taken": f"已由 3.7 深度仲裁代判并盖章: {suggested_grade}",
            "verified_errors": verified_errors,
            "rejected_errors": rejected_errors
        }
        store.set_autopilot_review(student_id, review_data)
        updated["autopilot_review"] = review_data

        return {
            "success": True,
            "student": updated,
            "grade": suggested_grade,
            "remark": remark,
            "rejected_errors": rejected_errors,
            "accepted_errors": verified_errors,
            "annotations": annotations,
            "stats": store.get_stats()
        }


autopilot = AutoPilot()
