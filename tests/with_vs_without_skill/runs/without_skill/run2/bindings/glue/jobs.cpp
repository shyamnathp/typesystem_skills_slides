// @snippet runner-runall
// Runner::runAll() calls the callback on its worker thread. Wrap the
// Python callable in a DoneCallback that takes the GIL for each call.
// The first exception raised by the callable is kept and re-raised
// once runAll() has returned; later callbacks are skipped.
PyObject *callable = %PYARG_1;
if (callable != Py_None && PyCallable_Check(callable) == 0) {
    PyErr_SetString(PyExc_TypeError,
                    "runAll(): onDone must be a callable or None");
    return {};
}
PyObject *errType = nullptr;
PyObject *errValue = nullptr;
PyObject *errTraceback = nullptr;
jobs::DoneCallback onDone;
if (callable != Py_None) {
    onDone = [callable, &errType, &errValue, &errTraceback]
             (const std::string &name, int result) {
        Shiboken::GilState gil;
        if (errType != nullptr)
            return;
        Shiboken::AutoDecRef pyName(
            PyUnicode_FromStringAndSize(name.data(), Py_ssize_t(name.size())));
        Shiboken::AutoDecRef pyResult(PyLong_FromLong(result));
        Shiboken::AutoDecRef ret(
            pyName.isNull() || pyResult.isNull()
            ? nullptr
            : PyObject_CallFunctionObjArgs(callable, pyName.object(),
                                           pyResult.object(), nullptr));
        if (ret.isNull())
            PyErr_Fetch(&errType, &errValue, &errTraceback);
    };
}
int total = 0;
Py_BEGIN_ALLOW_THREADS
total = %CPPSELF.runAll(onDone);
Py_END_ALLOW_THREADS
if (errType != nullptr) {
    PyErr_Restore(errType, errValue, errTraceback);
    return {};
}
%PYARG_0 = %CONVERTTOPYTHON[int](total);
// @snippet runner-runall
