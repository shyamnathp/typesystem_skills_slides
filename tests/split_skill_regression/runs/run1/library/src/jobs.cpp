#include "jobs/jobs.h"

#include <thread>
#include <utility>

namespace jobs {

Job::Job(std::string name) : m_name(std::move(name)) {}

Job::~Job() = default;

int Job::run()
{
    return int(m_name.size());
}

Job *Job::clone() const
{
    return new Job(m_name);
}

Runner::~Runner()
{
    for (Job *job : m_jobs)
        delete job;
}

void Runner::add(Job *job)
{
    m_jobs.push_back(job);
}

void Runner::addCopies(const Job &prototype, int count)
{
    for (int i = 0; i < count; ++i) {
        if (Job *copy = prototype.clone())
            m_jobs.push_back(copy);
    }
}

// Runs the jobs on a worker thread and waits for it to finish.
int Runner::runAll(const DoneCallback &onDone)
{
    int total = 0;
    std::thread worker([&] {
        for (Job *job : m_jobs) {
            const int result = job->run();
            total += result;
            if (onDone)
                onDone(job->name(), result);
        }
    });
    worker.join();
    return total;
}

std::vector<std::string> Runner::names() const
{
    std::vector<std::string> result;
    for (const Job *job : m_jobs)
        result.push_back(job->name());
    return result;
}

} // namespace jobs
