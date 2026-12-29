/**
 * Dashboard Functions
 * Handles button clicks and interactions for the dashboard
 */

// Test individual notification services
async function testService(serviceType) {
    const button = event.target;
    const originalText = button.textContent;

    // Show loading state
    button.disabled = true;
    button.textContent = 'Testing...';

    try {
        const response = await fetch(`/api/test/${serviceType}`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            }
        });

        const result = await response.json();

        if (response.ok) {
            showAlert(`${serviceType} test notification sent successfully!`, 'success');
        } else {
            showAlert(`${serviceType} test failed: ${result.error || 'Unknown error'}`, 'error');
        }
    } catch (error) {
        console.error('Test service error:', error);
        showAlert(`Failed to test ${serviceType}: Network error`, 'error');
    } finally {
        // Restore button state
        button.disabled = false;
        button.textContent = originalText;
    }
}

// Test all notification services
async function testAllNotifications() {
    const button = event.target;
    const originalText = button.textContent;

    // Show loading state
    button.disabled = true;
    button.textContent = 'Testing All...';

    try {
        const response = await fetch('/api/test/all', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            }
        });

        const result = await response.json();

        if (response.ok) {
            showAlert('Test notifications sent to all configured services!', 'success');
        } else {
            showAlert(`Test failed: ${result.error || 'Unknown error'}`, 'error');
        }
    } catch (error) {
        console.error('Test all notifications error:', error);
        showAlert('Failed to test notifications: Network error', 'error');
    } finally {
        // Restore button state
        button.disabled = false;
        button.textContent = originalText;
    }
}

// Note: showAlert function is provided by app.js

// Export functions for global access
window.testService = testService;
window.testAllNotifications = testAllNotifications;
