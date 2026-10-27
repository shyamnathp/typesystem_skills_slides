// @snippet runner-runall
// Runner::runAll() calls the callback (and Job::run(), which may be a
// Python override) on a worker thread while the calling thread waits
// in join(). The GIL must therefore be released around the call, and
// the callback must take the GIL itself.
PyObject *pyCallback = %PYARG_1;
if (pyCallback != Py_None && PyCallable_Check(pyCallback) == 0) {
    PyErr_SetString(PyExc_TypeError,
                    "runAll(): on_done must be a callable or None");
    return {};
}

// First exception raised by the callback. Later invocations are
// skipped and the exception is re-raised once runAll() returns.
PyObject *errType = nullptr;
PyObject *errValue = nullptr;
PyObject *errTraceback = nullptr;

jobs::DoneCallback callback;
if (pyCallback != Py_None) {
    callback = [pyCallback, &errType, &errValue, &errTraceback]
               (const std::string &name, int result) {
        Shiboken::GilState gil;
        if (errType != nullptr)
            return;
        Shiboken::AutoDecRef pyName(%CONVERTTOPYTHON[std::string](name));
        Shiboken::AutoDecRef pyResult(%CONVERTTOPYTHON[int](result));
        Shiboken::AutoDecRef ret(PyObject_CallFunctionObjArgs(
            pyCallback, pyName.object(), pyResult.object(), nullptr));
        if (ret.isNull())
            PyErr_Fetch(&errType, &errValue, &errTraceback);
    };
}

int total = 0;
Py_BEGIN_ALLOW_THREADS
total = %CPPSELF.runAll(callback);
Py_END_ALLOW_THREADS

if (errType != nullptr) {
    PyErr_Restore(errType, errValue, errTraceback);
    return {};
}
%PYARG_0 = %CONVERTTOPYTHON[int](total);
// @snippet runner-runall
